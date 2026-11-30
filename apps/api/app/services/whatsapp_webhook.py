"""WhatsApp Cloud API webhook: signature check, delivery statuses, inbound messages.

Meta retries deliveries and may send statuses out of order, so every update is
idempotent: inbound messages are keyed by ``wamid`` and statuses only move
forward (queued → sent → delivered → read; failed is terminal).
"""

from __future__ import annotations

import hashlib
import hmac
from datetime import datetime
from typing import Any

from pymongo.errors import DuplicateKeyError

from app.documents import WhatsAppMessage
from app.services import whatsapp as wa

OPT_OUT_WORDS = {"stop", "unsubscribe", "stop promotions", "stop all", "opt out", "optout"}
OPT_IN_WORDS = {"start", "subscribe", "unstop"}

# Statuses a row may be in for each forward move to apply.
_FORWARD_FROM = {
    "sent": ["queued"],
    "delivered": ["queued", "sent"],
    "read": ["queued", "sent", "delivered"],
}


def verify_signature(raw_body: bytes, header: str | None, secret: str) -> bool:
    """``X-Hub-Signature-256: sha256=<hex>`` — HMAC-SHA256 of the raw body with the app secret."""
    if not secret or not header:
        return False
    prefix, _, signature = str(header).partition("=")
    if prefix.strip().lower() != "sha256" or not signature:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


def _when(ts: Any) -> datetime:
    try:
        return datetime.utcfromtimestamp(int(ts))
    except (TypeError, ValueError, OverflowError, OSError):
        return datetime.utcnow()


async def process_payload(payload: dict) -> dict[str, int]:
    stats = {"statuses": 0, "messages": 0}
    if not isinstance(payload, dict) or payload.get("object") != "whatsapp_business_account":
        return stats
    for entry in payload.get("entry") or []:
        for change in (entry or {}).get("changes") or []:
            if (change or {}).get("field") != "messages":
                continue
            value = change.get("value") or {}
            names = {
                str(c.get("wa_id")): ((c.get("profile") or {}).get("name"))
                for c in value.get("contacts") or []
                if isinstance(c, dict)
            }
            for status in value.get("statuses") or []:
                if isinstance(status, dict):
                    await handle_status(status)
                    stats["statuses"] += 1
            for message in value.get("messages") or []:
                if isinstance(message, dict):
                    await handle_inbound(message, names)
                    stats["messages"] += 1
    return stats


async def handle_status(status: dict) -> None:
    wamid = str(status.get("id") or "").strip()
    new = str(status.get("status") or "").strip().lower()
    if not wamid or not new:
        return
    at = _when(status.get("timestamp"))
    coll = WhatsAppMessage.get_pymongo_collection()
    row = await coll.find_one({"wamid": wamid}, {"campaignId": 1, "phone": 1})

    if new == "failed":
        errors = status.get("errors") or [{}]
        err = errors[0] if isinstance(errors[0], dict) else {}
        details = (err.get("error_data") or {}).get("details") if isinstance(err.get("error_data"), dict) else None
        try:
            code = int(err.get("code")) if err.get("code") is not None else None
        except (TypeError, ValueError):
            code = None
        if row:
            res = await coll.update_one(
                {"_id": row["_id"], "status": {"$nin": ["failed", "cancelled"]}},
                {
                    "$set": {
                        "status": "failed",
                        "failedAt": at,
                        "errorCode": code,
                        "errorTitle": str(details or err.get("title") or err.get("message") or "failed")[:300],
                        "updatedAt": datetime.utcnow(),
                    }
                },
            )
            if res.modified_count:
                await wa.bump_campaign(row.get("campaignId"), "failed")
        if code == 131050:  # The user turned off marketing messages from this business.
            await wa.set_opt_out(status.get("recipient_id") or (row or {}).get("phone"), True, source="meta_131050")
        return

    if not row or new not in _FORWARD_FROM:
        return
    # read implies delivered: count both so the funnel stays consistent.
    steps = ["delivered", "read"] if new == "read" else [new]
    for step in steps:
        field = f"{step}At"
        res = await coll.update_one(
            {"_id": row["_id"], "status": {"$in": _FORWARD_FROM[step]}},
            {"$set": {"status": step, field: at, "updatedAt": datetime.utcnow()}},
        )
        if res.modified_count and step in {"delivered", "read"}:
            await wa.bump_campaign(row.get("campaignId"), step)


def _inbound_text(message: dict) -> tuple[str, str | None]:
    """(text, button payload) for the message types customers can send."""
    kind = str(message.get("type") or "")
    if kind == "text":
        return str((message.get("text") or {}).get("body") or ""), None
    if kind == "button":  # quick reply on a template
        button = message.get("button") or {}
        return str(button.get("text") or ""), button.get("payload")
    if kind == "interactive":
        inter = message.get("interactive") or {}
        reply = inter.get("button_reply") or inter.get("list_reply") or {}
        return str(reply.get("title") or ""), reply.get("id")
    if kind in {"image", "video", "audio", "document", "sticker"}:
        caption = (message.get(kind) or {}).get("caption")
        return str(caption or f"[{kind}]"), None
    return f"[{kind or 'message'}]", None


async def handle_inbound(message: dict, names: dict[str, str | None]) -> None:
    wamid = str(message.get("id") or "").strip()
    phone = wa.normalize_phone(message.get("from"))
    if not wamid or not phone:
        return
    at = _when(message.get("timestamp"))
    text, payload = _inbound_text(message)
    name = names.get(str(message.get("from")))
    row = WhatsAppMessage(
        direction="in",
        kind="inbound",
        phone=phone,
        recipientName=name,
        wamid=wamid,
        status="received",
        text=text[:2000],
        createdAt=at,
    )
    try:
        await row.insert()
    except DuplicateKeyError:
        return  # Meta redelivered a message we already handled.

    await wa.touch_inbound(phone, name=name, text=text, at=at)

    word = " ".join(text.lower().split())
    marker = " ".join(str(payload or "").lower().replace("_", " ").split())
    if word in OPT_OUT_WORDS or marker in OPT_OUT_WORDS:
        await wa.set_opt_out(phone, True, source="button" if payload else "keyword")
    elif word in OPT_IN_WORDS:
        await wa.set_opt_out(phone, False, source="keyword")

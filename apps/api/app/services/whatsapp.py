"""WhatsApp Cloud API: Graph client, admin preferences, templates, and opt-out state.

Credentials live in env (``WHATSAPP_*``); editable preferences live in the
``Setting`` doc ``whatsapp``. Every send function returns a result dict
(``{"ok": True, "wamid": ...}`` / ``{"ok": False, "code": ..., "error": ...}`` /
``{"skipped": True, "reason": ...}``) and never raises, like ``email_resend``.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

import httpx
from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app.config import get_settings
from app.documents import Setting, User, WhatsAppCampaign, WhatsAppContact, WhatsAppMessage

GRAPH_BASE = "https://graph.facebook.com"
SETTING_KEY = "whatsapp"
TEMPLATES_KEY = "whatsapp_templates"
ORDER_EVENTS = ("CONFIRMED", "SHIPPED", "DELIVERED", "CANCELLED")

DEFAULT_PREFS: dict[str, Any] = {
    "enabled": True,
    "abandoned": {"enabled": True, "minutes": 15, "template": "abandoned_cart", "language": "en"},
    "orders": {
        "CONFIRMED": {"enabled": True, "template": "order_confirmed", "language": "en"},
        "SHIPPED": {"enabled": True, "template": "order_shipped", "language": "en"},
        "DELIVERED": {"enabled": True, "template": "order_delivered", "language": "en"},
        "CANCELLED": {"enabled": True, "template": "order_cancelled", "language": "en"},
    },
}

_TEMPLATE_NAME = re.compile(r"^[a-z0-9_]{1,512}$")
_LANGUAGE = re.compile(r"^[a-z]{2,3}(_[A-Z]{2})?$")
_POSITIONAL_VAR = re.compile(r"\{\{\s*(\d+)\s*\}\}")
_NAMED_VAR = re.compile(r"\{\{\s*([a-z_][a-z0-9_]*)\s*\}\}")


# ---------------------------------------------------------------- credentials


def credentials() -> dict[str, str]:
    s = get_settings()
    return {
        "token": str(s.whatsapp_access_token or "").strip(),
        "phoneNumberId": str(s.whatsapp_phone_number_id or "").strip(),
        "wabaId": str(s.whatsapp_waba_id or "").strip(),
        "version": str(s.meta_graph_version or "v23.0").strip() or "v23.0",
    }


def is_configured() -> bool:
    creds = credentials()
    return bool(creds["token"] and creds["phoneNumberId"])


def app_secret() -> str:
    return str(get_settings().whatsapp_app_secret or "").strip()


def verify_token() -> str:
    return str(get_settings().whatsapp_verify_token or "").strip()


# ---------------------------------------------------------------- formatting


def normalize_phone(phone: str | None) -> str | None:
    """Digits with country code (WhatsApp ``wa_id`` form). Bare 10-digit numbers are Indian."""
    if not phone:
        return None
    digits = re.sub(r"\D", "", str(phone))
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 10:
        digits = f"91{digits}"
    elif len(digits) == 11 and digits.startswith("0"):
        digits = f"91{digits[1:]}"
    if not 11 <= len(digits) <= 15:
        return None
    return digits


def phone_regex(normalized: str) -> str:
    """Matches the same number however a User stored it ("+91 98765 43210", "09876543210", ...)."""
    indian = normalized.startswith("91") and len(normalized) == 12
    local = normalized[2:] if indian else normalized
    prefix = r"(?:\+?\D*91|0)?" if indian else r"\+?"
    return rf"^\D*{prefix}\D*{re.escape(local[0])}" + "".join(rf"\D*{d}" for d in local[1:]) + r"\D*$"


def first_name(name: str | None) -> str:
    parts = str(name or "").strip().split()
    if not parts or parts[0].lower() in {"guest", "customer"}:
        return "there"
    return parts[0]


def inr_amount(value: Any) -> str:
    try:
        n = float(value or 0)
    except (TypeError, ValueError):
        n = 0.0
    return f"{int(n):,}" if n == int(n) else f"{n:,.2f}"


def clean_param(value: Any) -> str:
    """Template text params may not contain newlines/tabs or 4+ spaces, nor be empty."""
    text = re.sub(r"[\r\n\t]+", " ", str(value if value is not None else ""))
    text = re.sub(r" {4,}", "   ", text).strip()
    return text[:1024] or "-"


# ---------------------------------------------------------------- templates


def template_shape(template: dict | None) -> dict[str, Any] | None:
    """What a synced template expects: header format, body variables, dynamic URL buttons."""
    if not isinstance(template, dict):
        return None
    named = str(template.get("parameter_format") or "").upper() == "NAMED"
    shape: dict[str, Any] = {"headerFormat": None, "headerVars": 0, "bodyVars": [], "named": named, "urlButtons": []}
    for comp in template.get("components") or []:
        kind = str(comp.get("type") or "").upper()
        text = str(comp.get("text") or "")
        if kind == "HEADER":
            shape["headerFormat"] = str(comp.get("format") or "TEXT").upper()
            shape["headerVars"] = len(_vars(text, named))
        elif kind == "BODY":
            shape["bodyVars"] = _vars(text, named)
        elif kind == "BUTTONS":
            for index, button in enumerate(comp.get("buttons") or []):
                if str(button.get("type") or "").upper() == "URL" and "{{" in str(button.get("url") or ""):
                    shape["urlButtons"].append(index)
    return shape


def _vars(text: str, named: bool) -> list[str]:
    pattern = _NAMED_VAR if named else _POSITIONAL_VAR
    seen: list[str] = []
    for match in pattern.findall(text or ""):
        if match not in seen:
            seen.append(match)
    if not named:
        seen.sort(key=int)
    return seen


def build_components(
    template: dict | None,
    *,
    body_params: list[Any] | None = None,
    header_media_url: str | None = None,
    header_text: str | None = None,
    button_suffix: str | None = None,
) -> list[dict]:
    """Template ``components`` for a send, shaped by the synced template when we have it."""
    params = [clean_param(p) for p in (body_params or [])]
    shape = template_shape(template)
    comps: list[dict] = []

    if shape is None:
        # Unknown template (not synced): body only. A header or button the
        # template doesn't have is rejected, so don't guess — Meta's error
        # shows in the message log if the template does need them.
        if params:
            comps.append({"type": "body", "parameters": [{"type": "text", "text": p} for p in params]})
        return comps

    fmt = shape["headerFormat"]
    if fmt in {"IMAGE", "VIDEO", "DOCUMENT"} and header_media_url:
        media = fmt.lower()
        comps.append({"type": "header", "parameters": [{"type": media, media: {"link": header_media_url}}]})
    elif fmt == "TEXT" and shape["headerVars"]:
        comps.append({"type": "header", "parameters": [{"type": "text", "text": clean_param(header_text)}]})

    names = shape["bodyVars"]
    if names:
        body = []
        for name, value in zip(names, params):
            row = {"type": "text", "text": value}
            if shape["named"]:
                row["parameter_name"] = name
            body.append(row)
        comps.append({"type": "body", "parameters": body})

    if button_suffix and shape["urlButtons"]:
        comps.append(_url_button(shape["urlButtons"][0], button_suffix))
    return comps


def _url_button(index: int, suffix: str) -> dict:
    return {
        "type": "button",
        "sub_type": "url",
        "index": str(index),
        "parameters": [{"type": "text", "text": str(suffix)}],
    }


async def cached_templates() -> dict[str, Any]:
    row = await Setting.find_one(Setting.key == TEMPLATES_KEY)
    value = row.value if row and isinstance(row.value, dict) else {}
    return {"items": list(value.get("items") or []), "syncedAt": value.get("syncedAt")}


async def find_template(name: str | None, language: str | None = None) -> dict | None:
    if not name:
        return None
    items = (await cached_templates())["items"]
    matches = [t for t in items if t.get("name") == name]
    if language:
        exact = [t for t in matches if t.get("language") == language]
        matches = exact or matches
    return matches[0] if matches else None


_last_auto_sync: float | None = None
AUTO_SYNC_SECONDS = 600


async def ensure_template(name: str | None, language: str | None = None) -> dict | None:
    """Cached template, re-syncing from Meta (at most every 10 min) when it's missing."""
    global _last_auto_sync
    found = await find_template(name, language)
    if found or not name or not is_configured():
        return found
    import time

    now = time.monotonic()
    if _last_auto_sync is not None and now - _last_auto_sync < AUTO_SYNC_SECONDS:
        return None
    _last_auto_sync = now
    if (await sync_templates()).get("ok"):
        return await find_template(name, language)
    return None


async def sync_templates() -> dict[str, Any]:
    result = await list_templates()
    if not result.get("ok"):
        return result
    value = {"items": result["items"], "syncedAt": datetime.utcnow().isoformat()}
    row = await Setting.find_one(Setting.key == TEMPLATES_KEY)
    if row:
        row.value = value
        await row.save()
    else:
        await Setting(key=TEMPLATES_KEY, value=value).insert()
    return {"ok": True, **value}


# ---------------------------------------------------------------- Graph API


async def _graph(method: str, path: str, *, params: dict | None = None, json: dict | None = None) -> tuple[int, dict]:
    creds = credentials()
    url = f"{GRAPH_BASE}/{creds['version']}/{path.lstrip('/')}"
    async with httpx.AsyncClient(timeout=20) as client:
        resp = await client.request(
            method, url, params=params, json=json, headers={"Authorization": f"Bearer {creds['token']}"}
        )
    try:
        body = resp.json()
    except ValueError:
        body = {"raw": resp.text[:500]}
    return resp.status_code, body if isinstance(body, dict) else {"data": body}


def _error_result(status: int, body: dict) -> dict[str, Any]:
    err = body.get("error") if isinstance(body.get("error"), dict) else {}
    try:
        code = int(err.get("code")) if err.get("code") is not None else None
    except (TypeError, ValueError):
        code = None
    details = (err.get("error_data") or {}).get("details") if isinstance(err.get("error_data"), dict) else None
    message = err.get("error_user_msg") or details or err.get("message") or body.get("raw") or f"HTTP {status}"
    return {"ok": False, "status": status, "code": code, "error": str(message)[:300]}


async def send_template(phone: str | None, template: str, language: str, components: list[dict] | None = None) -> dict[str, Any]:
    to = normalize_phone(phone)
    if not to:
        return {"skipped": True, "reason": "no_phone"}
    if not is_configured():
        return {"skipped": True, "reason": "not_configured"}
    tpl: dict[str, Any] = {"name": template, "language": {"code": language or "en"}}
    if components:
        tpl["components"] = components
    payload = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to, "type": "template", "template": tpl}
    try:
        status, body = await _graph("POST", f"{credentials()['phoneNumberId']}/messages", json=payload)
    except httpx.HTTPError as exc:
        return {"ok": False, "code": None, "error": f"network: {exc}"[:300]}
    messages = body.get("messages") if isinstance(body.get("messages"), list) else []
    if 200 <= status < 300 and messages and messages[0].get("id"):
        return {"ok": True, "wamid": messages[0]["id"], "to": to}
    return _error_result(status, body)


async def list_templates() -> dict[str, Any]:
    creds = credentials()
    if not (creds["token"] and creds["wabaId"]):
        return {"ok": False, "error": "WHATSAPP_ACCESS_TOKEN and WHATSAPP_WABA_ID are required"}
    items: list[dict] = []
    params: dict[str, Any] = {"fields": "name,language,status,category,parameter_format,components", "limit": 100}
    try:
        for _ in range(10):  # 1,000 templates is plenty
            status, body = await _graph("GET", f"{creds['wabaId']}/message_templates", params=params)
            if not 200 <= status < 300:
                return _error_result(status, body)
            items.extend(t for t in body.get("data") or [] if isinstance(t, dict))
            after = ((body.get("paging") or {}).get("cursors") or {}).get("after")
            if not after or not (body.get("paging") or {}).get("next"):
                break
            params["after"] = after
    except httpx.HTTPError as exc:
        return {"ok": False, "error": f"network: {exc}"[:300]}
    items.sort(key=lambda t: (str(t.get("name")), str(t.get("language"))))
    return {"ok": True, "items": items}


async def phone_info() -> dict[str, Any]:
    """Display number, verified name, quality rating, and messaging tier of the sender."""
    if not is_configured():
        return {"ok": False, "error": "not_configured"}
    path = credentials()["phoneNumberId"]
    base = "display_phone_number,verified_name,quality_rating"
    try:
        status, body = await _graph("GET", path, params={"fields": f"{base},messaging_limit_tier"})
        if not 200 <= status < 300:  # The tier field isn't available on every account.
            status, body = await _graph("GET", path, params={"fields": base})
    except httpx.HTTPError as exc:
        return {"ok": False, "error": f"network: {exc}"[:300]}
    if not 200 <= status < 300:
        return _error_result(status, body)
    return {
        "ok": True,
        "displayPhoneNumber": body.get("display_phone_number"),
        "verifiedName": body.get("verified_name"),
        "qualityRating": body.get("quality_rating"),
        "messagingLimitTier": body.get("messaging_limit_tier"),
    }


# ---------------------------------------------------------------- preferences


def _merge_event(defaults: dict, stored: Any) -> dict:
    out = dict(defaults)
    if isinstance(stored, dict):
        if "enabled" in stored:
            out["enabled"] = bool(stored["enabled"])
        name = str(stored.get("template") or "").strip().lower()
        if _TEMPLATE_NAME.match(name):
            out["template"] = name
        lang = str(stored.get("language") or "").strip()
        if _LANGUAGE.match(lang):
            out["language"] = lang
        if "minutes" in defaults:
            try:
                out["minutes"] = max(1, min(int(stored.get("minutes", defaults["minutes"])), 24 * 60))
            except (TypeError, ValueError):
                pass
    return out


def _normalize_prefs(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    orders = raw.get("orders") if isinstance(raw.get("orders"), dict) else {}
    return {
        "enabled": bool(raw.get("enabled", DEFAULT_PREFS["enabled"])),
        "abandoned": _merge_event(DEFAULT_PREFS["abandoned"], raw.get("abandoned")),
        "orders": {event: _merge_event(DEFAULT_PREFS["orders"][event], orders.get(event)) for event in ORDER_EVENTS},
    }


async def get_prefs() -> dict[str, Any]:
    row = await Setting.find_one(Setting.key == SETTING_KEY)
    return _normalize_prefs(row.value if row else None)


async def save_prefs(body: dict | None) -> dict[str, Any]:
    current = await get_prefs()
    body = body if isinstance(body, dict) else {}
    merged = {
        "enabled": body.get("enabled", current["enabled"]),
        "abandoned": {**current["abandoned"], **(body.get("abandoned") or {})},
        "orders": {
            event: {**current["orders"][event], **((body.get("orders") or {}).get(event) or {})}
            for event in ORDER_EVENTS
        },
    }
    prefs = _normalize_prefs(merged)
    row = await Setting.find_one(Setting.key == SETTING_KEY)
    if row:
        row.value = prefs
        await row.save()
    else:
        await Setting(key=SETTING_KEY, value=prefs).insert()
    return prefs


# ---------------------------------------------------------------- contacts / opt-out


async def get_contact(phone: str | None) -> WhatsAppContact | None:
    to = normalize_phone(phone)
    if not to:
        return None
    return await WhatsAppContact.find_one(WhatsAppContact.phone == to)


async def _upsert_contact(phone: str) -> WhatsAppContact:
    contact = await WhatsAppContact.find_one(WhatsAppContact.phone == phone)
    if contact:
        return contact
    contact = WhatsAppContact(phone=phone)
    try:
        await contact.insert()
    except DuplicateKeyError:
        contact = await WhatsAppContact.find_one(WhatsAppContact.phone == phone)
    return contact


async def is_opted_out(phone: str | None) -> bool:
    contact = await get_contact(phone)
    return bool(contact and contact.optedOut)


async def set_opt_out(phone: str | None, opted_out: bool, *, source: str) -> WhatsAppContact | None:
    """Opt a number out of (or back into) marketing; mirrors onto matching User accounts."""
    to = normalize_phone(phone)
    if not to:
        return None
    contact = await _upsert_contact(to)
    now = datetime.utcnow()
    contact.optedOut = bool(opted_out)
    contact.optedOutAt = now if opted_out else None
    contact.optOutSource = source if opted_out else None
    contact.updatedAt = now
    await contact.save()
    await User.get_pymongo_collection().update_many(
        {"phone": {"$regex": phone_regex(to)}},
        {"$set": {"whatsappSubscribed": not opted_out, "updatedAt": now}},
    )
    return contact


async def touch_inbound(phone: str, *, name: str | None, text: str | None, at: datetime) -> WhatsAppContact:
    contact = await _upsert_contact(phone)
    contact.lastInboundAt = at
    contact.lastInboundText = (text or "")[:500] or None
    if name and not contact.name:
        contact.name = name[:120]
    contact.updatedAt = datetime.utcnow()
    await contact.save()
    return contact


# ---------------------------------------------------------------- tracked sends


async def bump_campaign(campaign_id: Any, *counters: str) -> None:
    if campaign_id is None or not counters:
        return
    cid = ObjectId(str(campaign_id)) if ObjectId.is_valid(str(campaign_id)) else campaign_id
    await WhatsAppCampaign.get_pymongo_collection().update_one(
        {"_id": cid}, {"$inc": {f"counts.{c}": 1 for c in counters}}
    )


async def record_result(row: WhatsAppMessage, result: dict[str, Any]) -> None:
    """Apply a send result to a queued row atomically (a webhook may race us)."""
    now = datetime.utcnow()
    coll = WhatsAppMessage.get_pymongo_collection()
    if result.get("ok"):
        update = {"$set": {"status": "sent", "wamid": result["wamid"], "sentAt": now, "updatedAt": now}, "$inc": {"attempts": 1}}
        res = await coll.update_one({"_id": row.id, "status": "queued"}, update)
        if res.modified_count:
            row.status, row.wamid, row.sentAt = "sent", result["wamid"], now
            await bump_campaign(row.campaignId, "sent")
        return
    update = {
        "$set": {
            "status": "failed",
            "errorCode": result.get("code"),
            "errorTitle": str(result.get("error") or result.get("reason") or "failed")[:300],
            "failedAt": now,
            "updatedAt": now,
        },
        "$inc": {"attempts": 1},
    }
    res = await coll.update_one({"_id": row.id, "status": "queued"}, update)
    if res.modified_count:
        row.status = "failed"
        await bump_campaign(row.campaignId, "failed")
    if result.get("code") == 131050:
        await set_opt_out(row.phone, True, source="meta_131050")


async def send_tracked(
    *,
    phone: str | None,
    template: str,
    language: str,
    components: list[dict] | None,
    kind: str,
    dedupe_key: str | None = None,
    recipient_name: str | None = None,
    user_id: Any = None,
    checkout_id: Any = None,
    order_id: Any = None,
    event: str | None = None,
) -> dict[str, Any]:
    """Send one template and log it as a ``WhatsAppMessage``.

    With ``dedupe_key`` the row is claimed before sending; an existing claim
    means it was already sent. A failed send releases the claim so a later
    trigger can try again.
    """
    to = normalize_phone(phone)
    if not to:
        return {"skipped": True, "reason": "no_phone"}
    if not is_configured():
        return {"skipped": True, "reason": "not_configured"}
    row = WhatsAppMessage(
        direction="out",
        kind=kind,
        phone=to,
        recipientName=recipient_name,
        dedupeKey=dedupe_key,
        userId=user_id,
        checkoutId=checkout_id,
        orderId=order_id,
        event=event,
        templateName=template,
        language=language,
    )
    try:
        await row.insert()
    except DuplicateKeyError:
        return {"skipped": True, "reason": "already_sent"}

    try:
        result = await send_template(to, template, language, components)
    except Exception as exc:  # never let a send crash the caller
        result = {"ok": False, "code": None, "error": str(exc)[:300]}
    await record_result(row, result)
    if not result.get("ok") and dedupe_key:
        await WhatsAppMessage.get_pymongo_collection().update_one({"_id": row.id}, {"$unset": {"dedupeKey": ""}})
    return {**result, "messageId": str(row.id)}

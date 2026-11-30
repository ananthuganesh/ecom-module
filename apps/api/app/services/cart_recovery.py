"""Unguessable abandoned-cart recovery tokens."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from typing import Any

from app.documents import AbandonedCheckout

RECOVERY_TOKEN_BYTES = 32
RECOVERY_TOKEN_TTL_DAYS = 14


def new_recovery_token() -> str:
    return secrets.token_urlsafe(RECOVERY_TOKEN_BYTES)


def recovery_expiry(*, days: int = RECOVERY_TOKEN_TTL_DAYS) -> datetime:
    return datetime.utcnow() + timedelta(days=days)


def token_is_valid(checkout: AbandonedCheckout) -> bool:
    if not checkout or not (checkout.recoveryToken or "").strip():
        return False
    if (checkout.status or "").strip().lower() != "abandoned":
        return False
    expires = checkout.recoveryTokenExpiresAt
    if expires and expires < datetime.utcnow():
        return False
    return True


async def ensure_recovery_token(checkout: AbandonedCheckout) -> AbandonedCheckout:
    """Mint or refresh a recovery token. Caller should save if needed."""
    if token_is_valid(checkout):
        return checkout
    checkout.recoveryToken = new_recovery_token()
    checkout.recoveryTokenExpiresAt = recovery_expiry()
    return checkout


def public_checkout_dict(checkout: AbandonedCheckout) -> dict[str, Any]:
    """Serialize for browser upsert responses — never expose recoveryToken."""
    from app.serializers import doc_to_dict

    data = doc_to_dict(checkout)
    data.pop("recoveryToken", None)
    data.pop("recoveryTokenExpiresAt", None)
    return data


def recovery_site_base() -> str:
    import os

    return str(
        os.environ.get("PUBLIC_WEB_URL")
        or os.environ.get("NEXT_PUBLIC_SITE_URL")
        or ""
    ).rstrip("/")


def recovery_cart_url(checkout: AbandonedCheckout, *, site: str | None = None) -> str | None:
    token = (checkout.recoveryToken or "").strip()
    if not token:
        return None
    base = (site if site is not None else recovery_site_base()).rstrip("/")
    path = f"/cart/recover?token={token}"
    return f"{base}{path}" if base else path


def _channel_status(channel: Any) -> str | None:
    """Map a channel result dict to sent | skipped | failed."""
    if not isinstance(channel, dict):
        return None
    if channel.get("ok"):
        return "sent"
    if channel.get("skipped"):
        return "skipped"
    if channel.get("error") is not None or channel.get("ok") is False:
        return "failed"
    return None


def admin_checkout_dict(
    checkout: AbandonedCheckout,
    *,
    site: str | None = None,
    whatsapp_delivery: str | None = None,
) -> dict[str, Any]:
    """Admin list/detail payload — includes recoveryUrl, never raw recoveryToken.

    ``whatsapp_delivery`` is the latest WhatsAppMessage status for this checkout
    (delivered / read / failed from the webhook), when the caller looked it up.
    """
    data = public_checkout_dict(checkout)
    data["recoveryUrl"] = recovery_cart_url(checkout, site=site)

    last = dict(getattr(checkout, "recoveryLastResult", None) or {})
    for channel in ("email", "whatsapp"):
        result = last.get(channel) if isinstance(last.get(channel), dict) else None
        status = _channel_status(result)
        sent_at = last.get(f"{channel}SentAt")
        if not sent_at and result and result.get("ok"):
            sent_at = last.get("at") or getattr(checkout, "recoverySentAt", None)
        if status is None and sent_at:
            status = "sent"
        data[f"{channel}Status"] = status
        data[f"{channel}SentAt"] = sent_at.isoformat() if hasattr(sent_at, "isoformat") else sent_at

    if whatsapp_delivery in {"delivered", "read", "failed"}:
        data["whatsappStatus"] = whatsapp_delivery
    return data


async def whatsapp_delivery_by_checkout(checkout_ids: list[Any]) -> dict[str, str]:
    """Latest outbound WhatsApp status per checkout id, in one query."""
    from app.documents import WhatsAppMessage

    ids = [c for c in checkout_ids if c is not None]
    if not ids:
        return {}
    rows = await WhatsAppMessage.get_pymongo_collection().find(
        {"checkoutId": {"$in": ids}, "direction": "out"},
        {"checkoutId": 1, "status": 1, "createdAt": 1},
    ).sort("createdAt", 1).to_list(length=None)
    return {str(r["checkoutId"]): r.get("status") for r in rows}


def map_items_for_cart(items: list | None) -> list[dict[str, Any]]:
    """Map abandoned item shape → cart store shape (_id, qty, price, …)."""
    mapped: list[dict[str, Any]] = []
    for raw in items or []:
        if not isinstance(raw, dict):
            continue
        product_id = raw.get("productId") or raw.get("_id") or raw.get("product")
        if not product_id:
            continue
        qty = int(raw.get("quantity") or raw.get("qty") or 1)
        if qty < 1:
            qty = 1
        mapped.append(
            {
                "_id": str(product_id),
                "name": raw.get("name") or raw.get("productName") or "Product",
                "productName": raw.get("productName") or raw.get("name") or "Product",
                "price": float(raw.get("price") or 0),
                "qty": qty,
                "color": raw.get("color") or "",
                "size": raw.get("size") or "",
                "image": raw.get("image") or "",
                "countInStock": int(raw.get("countInStock") or raw.get("quantity") or qty or 1),
            }
        )
    return mapped


def shipping_from_customer_details(details: dict | None) -> dict[str, Any]:
    d = details or {}
    address = str(d.get("address") or "").strip()
    return {
        "name": d.get("name") or "",
        "phone": d.get("phone") or "",
        "email": d.get("email") or "",
        "address": address,
        "city": d.get("city") or "",
        "state": d.get("state") or "",
        "postalCode": d.get("postalCode") or d.get("pincode") or "",
        "country": d.get("country") or "India",
    }

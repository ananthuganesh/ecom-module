"""WhatsApp sends tied to store events: abandoned-cart reminders and order updates.

Both are gated by the admin preferences in ``services/whatsapp`` and never
raise. Abandoned-cart reminders are marketing, so they respect opt-outs; order
updates are utility messages and go to anyone with a phone on the order.
"""

from __future__ import annotations

import re
from typing import Any

from app.documents import AbandonedCheckout, Order, User
from app.services import whatsapp as wa

FALLBACK_HEADER_IMAGE = "/urban/about-1.jpg"


def _site() -> str:
    from app.services.email_templates import site_url

    return site_url().rstrip("/")


def absolute_url(value: str | None, *, base: str) -> str | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    if re.match(r"^https?://", raw, flags=re.I):
        return raw
    root = base if re.match(r"^https?://", base, flags=re.I) else f"https://{base}"
    return f"{root.rstrip('/')}/{raw.lstrip('/')}"


def header_image_ok(url: str | None) -> bool:
    """WhatsApp image headers take JPEG/PNG; WebP/AVIF don't render."""
    path = str(url or "").split("?", 1)[0].lower()
    return bool(path) and not path.endswith((".webp", ".avif", ".gif", ".svg"))


def _item_image(item: dict) -> str:
    for key in ("image", "thumbnail", "productImage"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, list):
            for entry in value:
                if isinstance(entry, str) and entry.strip():
                    return entry.strip()
    return ""


async def abandoned_header_image(checkout: AbandonedCheckout, *, site: str) -> str:
    """First JPEG/PNG of a cart item (cart line, then the product's variant/thumbnails), else the brand photo."""
    from app.services.product_resolve import resolve_product
    from app.services.variants import find_variant

    items = [i for i in checkout.items or [] if isinstance(i, dict)]
    for item in items:
        url = absolute_url(_item_image(item), base=site)
        if header_image_ok(url):
            return url
    for item in items[:3]:
        try:
            product = await resolve_product(str(item.get("productId") or item.get("_id") or item.get("product") or ""))
        except Exception:
            product = None
        if not product:
            continue
        variant = find_variant(product, color=str(item.get("color") or ""), size=str(item.get("size") or ""))
        candidates = list(getattr(variant, "images", None) or []) + list(product.thumbnails or [])
        for raw in candidates:
            url = absolute_url(raw, base=site)
            if header_image_ok(url):
                return url
    return absolute_url(FALLBACK_HEADER_IMAGE, base=site)


async def _checkout_user(checkout: AbandonedCheckout) -> User | None:
    from bson import ObjectId

    uid = getattr(checkout, "userId", None)
    if uid is None or not ObjectId.is_valid(str(uid)):
        return None
    try:
        return await User.get(ObjectId(str(uid)))
    except Exception:
        return None


def checkout_phone(checkout: AbandonedCheckout, user: User | None = None) -> str | None:
    details = checkout.customerDetails or {}
    return wa.normalize_phone(details.get("phone")) or wa.normalize_phone(getattr(user, "phone", None))


async def send_abandoned(checkout: AbandonedCheckout, user: User | None = None, *, dedupe: bool = True) -> dict[str, Any]:
    """Cart-recovery template: {{1}} first name, {{2}} "N pieces", {{3}} amount;
    image header; URL button suffix = recovery token (``/cart/recover?token={{1}}``)."""
    try:
        prefs = await wa.get_prefs()
        cfg = prefs["abandoned"]
        if not (prefs["enabled"] and cfg["enabled"]):
            return {"skipped": True, "reason": "disabled"}
        if not wa.is_configured():
            return {"skipped": True, "reason": "not_configured"}
        user = user or await _checkout_user(checkout)
        phone = checkout_phone(checkout, user)
        if not phone:
            return {"skipped": True, "reason": "no_phone"}
        if user is not None and getattr(user, "whatsappSubscribed", True) is False:
            return {"skipped": True, "reason": "unsubscribed"}
        if await wa.is_opted_out(phone):
            return {"skipped": True, "reason": "opted_out"}

        from app.services import cart_recovery

        await cart_recovery.ensure_recovery_token(checkout)
        await checkout.save()

        details = checkout.customerDetails or {}
        name = details.get("name") or getattr(user, "name", None) or ""
        count = sum(max(1, int(i.get("quantity") or i.get("qty") or 1)) for i in checkout.items or [] if isinstance(i, dict))
        pieces = "1 piece" if count == 1 else f"{count} pieces"
        site = _site()
        template = await wa.ensure_template(cfg["template"], cfg["language"])
        components = wa.build_components(
            template,
            body_params=[wa.first_name(name), pieces, wa.inr_amount(checkout.totalAmount)],
            header_media_url=await abandoned_header_image(checkout, site=site),
            button_suffix=checkout.recoveryToken,
        )
        return await wa.send_tracked(
            phone=phone,
            template=cfg["template"],
            language=cfg["language"],
            components=components,
            kind="abandoned",
            dedupe_key=f"abandoned:{checkout.id}" if dedupe else None,
            recipient_name=name or None,
            user_id=getattr(user, "id", None),
            checkout_id=checkout.id,
        )
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:300]}


def _order_params(event: str, order: Order, user: User | None) -> list[str]:
    from app.services import email_resend

    name = wa.first_name(email_resend._customer_name(order, user))
    ref = email_resend._order_ref(order)
    if event == "CONFIRMED":
        return [name, ref, wa.inr_amount(order.finalPrice)]
    if event == "SHIPPED":
        return [name, ref, str(order.awb or "pending")]
    return [name, ref]


async def notify_order_event_once(event: str, order: Order, user: User | None = None) -> dict[str, Any]:
    """Order update template, once per order+event. Body: {{1}} first name, {{2}} order
    number, then {{3}} amount (CONFIRMED) or AWB (SHIPPED). URL button suffix = order id
    (``/account/orders/{{1}}``)."""
    try:
        prefs = await wa.get_prefs()
        cfg = prefs["orders"].get(event)
        if not cfg or not (prefs["enabled"] and cfg["enabled"]):
            return {"skipped": True, "reason": "disabled"}
        if not wa.is_configured():
            return {"skipped": True, "reason": "not_configured"}
        from app.services import email_resend

        phone = email_resend._customer_phone(order, user)
        if not wa.normalize_phone(phone):
            return {"skipped": True, "reason": "no_phone"}
        template = await wa.ensure_template(cfg["template"], cfg["language"])
        components = wa.build_components(
            template,
            body_params=_order_params(event, order, user),
            button_suffix=str(order.id),
        )
        result = await wa.send_tracked(
            phone=phone,
            template=cfg["template"],
            language=cfg["language"],
            components=components,
            kind="order",
            dedupe_key=f"order:{order.id}:{event}",
            recipient_name=email_resend._customer_name(order, user),
            user_id=getattr(user, "id", None) or order.customerId,
            order_id=order.id,
            event=event,
        )
        if not result.get("ok") and not result.get("skipped"):
            print(f"[WhatsApp] order {event} failed: {result}")
        return result
    except Exception as exc:
        print(f"[WhatsApp] order {event} error: {exc}")
        return {"ok": False, "error": str(exc)[:300]}

"""Abandoned-checkout follow-up, run by a background loop from app lifespan.

Each pass:
1. marks unpaid gateway orders that went stale as abandoned (order_abandon);
2. sends a cart-recovery link for abandoned checkouts idle longer than the
   configured delay (WhatsApp prefs ``abandoned.minutes``, default 15) — by
   email (Resend) and WhatsApp, each when configured — once per checkout
   (``recoverySentAt``).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any

from bson import ObjectId

from app.documents import AbandonedCheckout, User

ABANDONED_MINUTES = 15
POLL_SECONDS = 60


async def _checkout_user(checkout: AbandonedCheckout) -> User | None:
    uid = getattr(checkout, "userId", None)
    if uid is None:
        return None
    try:
        if not isinstance(uid, ObjectId) and ObjectId.is_valid(str(uid)):
            uid = ObjectId(str(uid))
        return await User.get(uid)
    except Exception:
        return None


async def send_recovery_email(checkout: AbandonedCheckout, user: User | None = None) -> dict[str, Any]:
    """Email one checkout its recovery link. Returns the Resend result dict."""
    from app.services import cart_recovery
    from app.services import email_resend as email_svc

    await cart_recovery.ensure_recovery_token(checkout)
    await checkout.save()
    cart_link = cart_recovery.recovery_cart_url(checkout)
    return await email_svc.notify_abandoned_cart_email(checkout, cart_link=cart_link, user=user)


def _clean(result: dict[str, Any] | None) -> dict[str, Any]:
    return {k: v for k, v in (result or {}).items() if k != "response"}


def recovery_result(
    previous: dict | None, *, email: dict[str, Any] | None, whatsapp: dict[str, Any] | None
) -> dict[str, Any]:
    """Merge one send attempt into ``recoveryLastResult``; a channel not attempted keeps its old entry."""
    prev = dict(previous or {})
    now_iso = datetime.utcnow().isoformat()
    out: dict[str, Any] = {}
    for key, result in (("email", email), ("whatsapp", whatsapp)):
        if result is not None:
            out[key] = _clean(result)
            if result.get("ok"):
                out[f"{key}SentAt"] = now_iso
            elif prev.get(f"{key}SentAt"):
                out[f"{key}SentAt"] = prev[f"{key}SentAt"]
        elif key in prev:
            out[key] = prev[key]
            if prev.get(f"{key}SentAt"):
                out[f"{key}SentAt"] = prev[f"{key}SentAt"]
    return out


async def process_due_abandoned_recoveries() -> dict[str, Any]:
    from app.services import email_resend as email_svc
    from app.services import whatsapp as wa
    from app.services import whatsapp_notify

    prefs = await wa.get_prefs()
    email_ready = bool(email_svc._resend_api_key())
    wa_ready = wa.is_configured() and prefs["enabled"] and prefs["abandoned"]["enabled"]
    if not email_ready and not wa_ready:
        return {"skipped": True, "reason": "not_configured"}

    minutes = int(prefs["abandoned"].get("minutes") or ABANDONED_MINUTES)
    cutoff = datetime.utcnow() - timedelta(minutes=minutes)
    rows = (
        await AbandonedCheckout.find(
            AbandonedCheckout.status == "abandoned",
            AbandonedCheckout.recoverySentAt == None,  # noqa: E711
            AbandonedCheckout.lastActivityAt <= cutoff,
        )
        .limit(50)
        .to_list()
    )

    sent = failed = skipped = 0
    for checkout in rows:
        details = checkout.customerDetails or {}
        user = await _checkout_user(checkout)
        has_email = bool(str(details.get("email") or "").strip()) or bool(
            str(getattr(user, "email", None) or "").strip()
        )
        has_phone = bool(whatsapp_notify.checkout_phone(checkout, user))
        if not (email_ready and has_email) and not (wa_ready and has_phone):
            skipped += 1
            continue

        # Claim it first so a second worker doesn't send the same reminder.
        checkout.recoverySentAt = datetime.utcnow()
        await checkout.save()

        email_result: dict[str, Any] | None = None
        wa_result: dict[str, Any] | None = None
        if email_ready and has_email:
            try:
                email_result = await send_recovery_email(checkout, user)
            except Exception as exc:
                email_result = {"ok": False, "error": str(exc)[:300]}
        if wa_ready and has_phone:
            wa_result = await whatsapp_notify.send_abandoned(checkout, user)

        checkout.recoveryLastResult = recovery_result(
            checkout.recoveryLastResult, email=email_result, whatsapp=wa_result
        )
        results = [r for r in (email_result, wa_result) if r is not None]
        if any(r.get("ok") for r in results):
            sent += 1
        else:
            checkout.recoverySentAt = None
            if all(r.get("skipped") for r in results):
                skipped += 1
            else:
                failed += 1
        await checkout.save()

    return {
        "scanned": len(rows),
        "sent": sent,
        "failed": failed,
        "skipped": skipped,
        "cutoffMinutes": minutes,
        "emailReady": email_ready,
        "whatsappReady": wa_ready,
    }


async def abandoned_recovery_loop(stop_event: asyncio.Event) -> None:
    """Background poller started from app lifespan."""
    while not stop_event.is_set():
        try:
            from app.services import order_abandon

            mark_result = await order_abandon.mark_stale_unpaid_orders_abandoned()
            if mark_result.get("marked"):
                print(f"[Orders] Marked unpaid gateway exits abandoned: {mark_result}")
        except Exception as exc:
            print(f"[Orders] Abandon unpaid scan error: {exc}")
        try:
            result = await process_due_abandoned_recoveries()
            if result.get("sent"):
                print(f"[Recovery] Abandoned cart reminders: {result}")
        except Exception as exc:
            print(f"[Recovery] Abandoned scan error: {exc}")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=POLL_SECONDS)
        except asyncio.TimeoutError:
            pass

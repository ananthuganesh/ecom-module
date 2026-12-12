import hashlib
import hmac
import json
from datetime import datetime

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from app.deps import CurrentUser
from app.documents import Order, PaymentTransaction, User
from app.routers.orders import assign_order_number
from app.serializers import remap_order
from app.services import magic_checkout
from app.services import payment_instrument as pay_instrument
from app.services import razorpay_cfg
from app.services.fulfillment import process_full_order_flow
from app.services.rate_limit import rate_limit_dependency
from app.services.stock import apply_order_commitments, ensure_stock_for_payment

router = APIRouter(prefix="/api/payments", tags=["payments"])

# Razorpay states where the shopper has paid but the capture hasn't landed yet.
AWAITING_CAPTURE = {"authorized"}
REFUNDED_LIKE = {"refunded", "refund_pending", "partially_refunded"}


def payment_pending_response() -> JSONResponse:
    return JSONResponse(
        status_code=202,
        content={
            "success": False,
            "pending": True,
            "message": "Your payment is being confirmed. This usually takes a few seconds.",
        },
    )


def payment_receipt(order: Order) -> dict:
    """What the success page needs; addresses stay behind the account."""
    return {
        "_id": str(order.id),
        "finalPrice": order.finalPrice,
        "couponCode": order.couponCode,
        "orderNumber": order.orderNumber,
    }


async def _get_razorpay_creds() -> tuple[str, str]:
    return razorpay_cfg.require_creds()


async def _upgrade_guest_customer_from_order(order: Order) -> None:
    """Replace placeholder Guest User name/phone from shipping details (Urban Aana pattern)."""
    if not order.customerId:
        return
    try:
        user = await User.get(order.customerId)
    except Exception:
        return
    if not user:
        return

    ship = order.shippingAddress or {}
    ship_name = " ".join(
        str(
            ship.get("name")
            or ship.get("fullName")
            or f"{ship.get('firstName') or ''} {ship.get('lastName') or ''}"
        ).split()
    ).strip()
    ship_phone = str(ship.get("phone") or ship.get("mobile") or "").strip()

    changed = False
    current = (user.name or "").strip().lower()
    if (not current or current in {"guest user", "guest", "customer"}) and ship_name:
        user.name = ship_name
        changed = True
    if not (user.phone or "").strip() and ship_phone:
        digits = "".join(ch for ch in ship_phone if ch.isdigit())
        if len(digits) >= 10 and not digits.startswith("0000"):
            user.phone = digits[-10:]
            changed = True
    ship_email = str(ship.get("email") or "").strip().lower()
    if ship_email and not (user.email or "").strip():
        user.email = ship_email
        changed = True
    if changed:
        user.updatedAt = datetime.utcnow()
        await user.save()


async def _auto_refund_razorpay_payment(payment_id: str, *, reason: str) -> dict:
    """Full refund when we cannot fulfill after capture. Never invents success."""
    from app.services.razorpay_refund import refund_razorpay_payment

    return await refund_razorpay_payment(payment_id, reason=reason)


def _apply_auto_refund_to_order(order: Order, *, reason: str, result: dict) -> None:
    """Persist refund outcome. Only mark refunded when Razorpay confirms."""
    from app.services.razorpay_refund import apply_refund_to_order

    apply_refund_to_order(order, reason=reason, result=result)
    # Keep legacy auto-refund keys for existing admin/ops views.
    details = dict(order.transactionDetails or {})
    if result.get("ok"):
        refund = result.get("refund") or {}
        if isinstance(refund, dict) and refund.get("id"):
            details["autoRefundId"] = refund["id"]
        if result.get("amount_refunded") is not None:
            details["autoRefundAmount"] = result["amount_refunded"]
        details["autoRefundReason"] = reason
        order.transactionDetails = details
    else:
        details["autoRefundReason"] = reason
        order.transactionDetails = details


async def _prepare_magic_payment(order: Order, txn: PaymentTransaction, payment: dict, rz_order_id: str) -> bool:
    """Magic Checkout: copy address/fee/coupon from Razorpay and check the amount.

    The Razorpay order was created for the item total only; delivery and the
    coupon were added in the popup, so the captured amount is checked against
    our own rates instead of the transaction's original amount. Returns False
    when the payment was refused (and refunded); True otherwise, including for
    orders that are not Magic Checkout ones.
    """
    if not magic_checkout.is_magic_order(order):
        return True
    status = str(order.paymentStatus or "").lower()
    if status == "paid":
        return True
    if status in {"refunded", "refund_pending", "partially_refunded"}:
        return False

    import razorpay

    key_id, key_secret = await _get_razorpay_creds()
    try:
        rz_order = razorpay.Client(auth=(key_id, key_secret)).order.fetch(rz_order_id)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Could not fetch order from payment provider") from exc

    paid = int(payment.get("amount") or 0)
    try:
        await magic_checkout.prepare_paid_order(order, rz_order or {}, paid)
    except magic_checkout.MagicAmountMismatch as exc:
        rz_payment_id = str(payment.get("id") or "")
        refund_result = await _auto_refund_razorpay_payment(rz_payment_id, reason="magic_amount_mismatch")
        _apply_auto_refund_to_order(order, reason="magic_amount_mismatch", result=refund_result)
        details = dict(order.transactionDetails or {})
        details["magicMismatch"] = str(exc)
        order.transactionDetails = details
        await order.save()
        txn.status = "failed"
        txn.failureReason = f"Magic Checkout amount mismatch: {exc}"
        txn.updatedAt = datetime.utcnow()
        await txn.save()
        print(f"[Payment] Magic Checkout refused {order.id}: {exc}")
        return False

    # One-click orders start without an account; attach one now the phone is verified.
    linked = await magic_checkout.link_customer(order)
    if linked is not None and not txn.userId:
        txn.userId = linked.id
    txn.amountInPaise = paid
    txn.updatedAt = datetime.utcnow()
    await txn.save()
    return True


async def _finalize_paid_order(order: Order, *, rz_payment_id: str, payment: dict, user: User | None = None) -> None:
    # Idempotent: already paid with this payment.
    if str(order.paymentStatus or "").lower() == "paid":
        if order.razorpayPaymentId and str(order.razorpayPaymentId) != str(rz_payment_id):
            await _auto_refund_razorpay_payment(
                rz_payment_id,
                reason="duplicate_payment_already_paid",
            )
            raise HTTPException(
                status_code=409,
                detail="Order already paid; duplicate payment is being refunded",
            )
        await assign_order_number(order)
        await apply_order_commitments(order)
        return

    # Stock before money permanence: re-reserve if TTL/abandon released the hold.
    try:
        await ensure_stock_for_payment(order)
    except HTTPException as stock_exc:
        refund_result = await _auto_refund_razorpay_payment(
            rz_payment_id, reason="stock_unavailable_at_capture"
        )
        _apply_auto_refund_to_order(
            order, reason="stock_unavailable_at_capture", result=refund_result
        )
        details = dict(order.transactionDetails or {})
        details["stockFailureReason"] = str(stock_exc.detail)
        order.transactionDetails = details
        await order.save()
        if refund_result.get("ok"):
            detail = "Item no longer available. Payment has been refunded."
        else:
            detail = (
                "Item no longer available. Automatic refund failed — "
                "our team will refund you shortly."
            )
        raise HTTPException(status_code=409, detail=detail) from stock_exc

    col = Order.get_pymongo_collection()
    paid_fields = {
        "paymentStatus": "paid",
        "razorpayPaymentId": rz_payment_id,
        "transactionDetails.paymentStatus": "paid",
        "updatedAt": datetime.utcnow(),
    }
    # A retry can open a newer Razorpay order; record the one actually paid.
    if payment.get("order_id"):
        paid_fields["razorpayOrderId"] = str(payment["order_id"])
    claim = await col.find_one_and_update(
        {
            "_id": order.id,
            "paymentStatus": {"$nin": ["paid", "refunded", "partially_refunded", "refund_pending"]},
        },
        {"$set": paid_fields},
    )
    if claim is None:
        refreshed = await Order.get(order.id)
        if refreshed and str(refreshed.paymentStatus or "").lower() == "paid":
            if refreshed.razorpayPaymentId and str(refreshed.razorpayPaymentId) != str(rz_payment_id):
                await _auto_refund_razorpay_payment(
                    rz_payment_id,
                    reason="duplicate_payment_race",
                )
            await assign_order_number(refreshed)
            await apply_order_commitments(refreshed)
            order.orderNumber = refreshed.orderNumber
            order.paymentStatus = refreshed.paymentStatus
            order.transactionDetails = dict(refreshed.transactionDetails or {})
            return
        raise HTTPException(status_code=409, detail="Could not finalize payment status")

    # Paid: now it earns a display number (UA1000…).
    await assign_order_number(order)
    order = await Order.get(order.id) or order
    pay_instrument.apply_instrument_to_order(order, payment)
    from app.services.order_abandon import (
        mark_checkouts_converted_for_order,
        revive_abandoned_on_payment,
    )

    revive_abandoned_on_payment(order)
    order.updatedAt = datetime.utcnow()
    await order.save()

    try:
        await mark_checkouts_converted_for_order(order, user=user)
    except Exception as exc:
        print(f"[Payment] Abandoned checkout convert failed: {exc}")

    try:
        await apply_order_commitments(order)
    except Exception as commit_exc:
        refund_result = await _auto_refund_razorpay_payment(
            rz_payment_id, reason="stock_commit_failed"
        )
        _apply_auto_refund_to_order(order, reason="stock_commit_failed", result=refund_result)
        await order.save()
        if refund_result.get("ok"):
            detail = "Could not allocate stock. Payment has been refunded."
        else:
            detail = (
                "Could not allocate stock. Automatic refund failed — "
                "our team will refund you shortly."
            )
        raise HTTPException(status_code=409, detail=detail) from commit_exc

    await _upgrade_guest_customer_from_order(order)
    try:
        from app.services import erp_ops

        await erp_ops.ensure_order_invoice_safe(order, actor=user, context="payment_paid")
    except Exception:
        pass
    try:
        actor = user or (await User.get(order.customerId) if order.customerId else None)
        if actor:
            await process_full_order_flow(order, actor)
    except Exception as exc:
        order.shippingStatus = "Shipping Sync Failed"
        await order.save()
        print(f"[Payment] Fulfillment update failed: {exc}")
    # Server-side purchase for GA4 and Meta. Reached once per order: the atomic
    # paymentStatus claim above lets only one of verify/webhook get this far.
    try:
        from app.services import conversions

        conv_user = user or (await User.get(order.customerId) if order.customerId else None)
        await conversions.send_purchase(order, conv_user)
    except Exception as exc:  # noqa: BLE001
        print(f"[Conversions] purchase: {exc}")

    try:
        from app.services import email_resend as email_svc

        notify_user = user or (await User.get(order.customerId) if order.customerId else None)
        await email_svc.notify_order_email_once("CONFIRMED", order, notify_user)
        await email_svc.notify_staff_new_order(order, notify_user)
    except Exception as exc:
        print(f"[Notify] orderPaid: {exc}")


@router.get("/config")
async def payment_config():
    """Public checkout config (no secrets)."""
    prefs = await razorpay_cfg.get_prefs()
    return {
        "razorpayConfigured": prefs["isConnected"],
        "magicCheckout": bool(prefs["isConnected"] and await magic_checkout.is_enabled()),
    }


async def open_razorpay_order(order: Order, *, user_id=None) -> dict:
    """Razorpay order for an unpaid local order, reusing an open one on retry."""
    local_order_id = str(order.id)
    user_ref = str(user_id) if user_id else ""
    # Reuse open Razorpay order to avoid duplicate captures on retry.
    if order.razorpayOrderId:
        existing_txn = await PaymentTransaction.find_one(
            PaymentTransaction.orderId == order.id,
            PaymentTransaction.razorpayOrderId == order.razorpayOrderId,
        )
        expected_paise = int(round(float(order.finalPrice) * 100))
        txn_paise = int(existing_txn.amountInPaise or 0) if existing_txn else 0
        reusable = (
            existing_txn
            and str(existing_txn.status or "").lower() in ("created", "attempted", "")
            and txn_paise == expected_paise
            and expected_paise >= 100
        )
        if reusable:
            # Confirm the Razorpay order is still open; otherwise create a fresh one.
            try:
                import razorpay

                key_id, key_secret = await _get_razorpay_creds()
                client = razorpay.Client(auth=(key_id, key_secret))
                remote = client.order.fetch(order.razorpayOrderId)
                remote_status = str((remote or {}).get("status") or "").lower()
                if remote_status in ("created", "attempted"):
                    return {
                        "razorpayOrder": {
                            "id": order.razorpayOrderId,
                            "amount": txn_paise,
                            "currency": existing_txn.currency or "INR",
                        },
                        "keyId": key_id,
                        "razorpayOrderId": order.razorpayOrderId,
                        "amount": txn_paise,
                        "currency": existing_txn.currency or "INR",
                        "reused": True,
                    }
            except Exception:
                # Fall through and create a new Razorpay order.
                pass
            # Stale / paid / missing remote order — clear for recreation.
            order.razorpayOrderId = None
            await order.save()
            if existing_txn and str(existing_txn.status or "").lower() in ("created", "attempted", ""):
                existing_txn.status = "superseded"
                existing_txn.updatedAt = datetime.utcnow()
                await existing_txn.save()

    key_id, key_secret = await _get_razorpay_creds()
    amount_paise = int(round(float(order.finalPrice) * 100))
    if amount_paise < 100:
        raise HTTPException(status_code=400, detail="Order amount is too low for online payment")
    if magic_checkout.is_magic_order(order):
        payload: dict = await magic_checkout.order_payload(order, user_id=user_ref)
    else:
        payload = {
            "currency": "INR",
            "amount": amount_paise,
            "receipt": str(local_order_id)[:40],
            "notes": {"localOrderId": str(local_order_id), "userId": user_ref},
        }

    try:
        import razorpay

        client = razorpay.Client(auth=(key_id, key_secret))
        rz_order = client.order.create(payload)
    except Exception as exc:
        raise HTTPException(status_code=502, detail="Payment provider error") from exc

    await PaymentTransaction(
        orderId=order.id,
        userId=user_id,
        razorpayOrderId=rz_order["id"],
        amountInPaise=int(payload["amount"]),
        currency="INR",
        status="created",
    ).insert()
    order.razorpayOrderId = rz_order["id"]
    order.paymentMethod = "razorpay"
    await order.save()
    return {
        "razorpayOrder": rz_order,
        "keyId": key_id,
        "razorpayOrderId": rz_order["id"],
        "amount": int(payload["amount"]),
        "currency": "INR",
        "magicCheckout": magic_checkout.is_magic_order(order),
    }


@router.post("/create-order")
async def create_razorpay_order(
    body: dict,
    user: CurrentUser,
    _: None = Depends(rate_limit_dependency("pay-create", limit=30)),
):
    local_order_id = body.get("localOrderId") or body.get("orderId")
    if not local_order_id or not ObjectId.is_valid(str(local_order_id)):
        raise HTTPException(status_code=400, detail="localOrderId required")
    order = await Order.get(ObjectId(local_order_id))
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if str(order.customerId) != str(user.id) and not user.isAdmin:
        raise HTTPException(status_code=403, detail="Unauthorized: This order does not belong to you")
    if order.paymentStatus == "paid":
        raise HTTPException(status_code=400, detail="This order has already been paid")

    return await open_razorpay_order(order, user_id=user.id)


@router.post("/verify")
async def verify_payment(
    body: dict,
    user: CurrentUser,
    _: None = Depends(rate_limit_dependency("pay-verify", limit=30)),
):
    rz_order_id = body.get("razorpay_order_id") or body.get("razorpayOrderId")
    rz_payment_id = body.get("razorpay_payment_id") or body.get("razorpayPaymentId")
    rz_signature = body.get("razorpay_signature") or body.get("razorpaySignature")
    local_order_id = body.get("localOrderId") or body.get("orderId")

    if not all([rz_order_id, rz_payment_id, rz_signature, local_order_id]):
        raise HTTPException(status_code=400, detail="Missing payment verification fields")

    order = await Order.get(ObjectId(str(local_order_id)))
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if str(order.customerId) != str(user.id) and not user.isAdmin:
        raise HTTPException(status_code=403, detail="Unauthorized")

    txn = await PaymentTransaction.find_one(
        PaymentTransaction.razorpayOrderId == rz_order_id,
        PaymentTransaction.orderId == order.id,
    )
    if not txn:
        txn = await PaymentTransaction.find_one(PaymentTransaction.razorpayOrderId == rz_order_id)
        if not txn or str(txn.orderId) != str(order.id):
            raise HTTPException(status_code=400, detail="Payment transaction does not match order")
    if str(txn.userId) != str(user.id) and not user.isAdmin:
        raise HTTPException(status_code=403, detail="Payment transaction does not belong to user")

    _, key_secret = await _get_razorpay_creds()
    expected = hmac.new(
        key_secret.encode("utf-8"),
        f"{rz_order_id}|{rz_payment_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected, rz_signature):
        txn.status = "failed"
        txn.failureReason = "Invalid signature"
        await txn.save()
        raise HTTPException(status_code=400, detail="Invalid payment signature")

    import razorpay

    key_id, _ = await _get_razorpay_creds()
    client = razorpay.Client(auth=(key_id, key_secret))
    try:
        payment = client.payment.fetch(rz_payment_id)
    except Exception as exc:
        txn.status = "failed"
        txn.failureReason = f"Razorpay fetch failed: {exc}"
        await txn.save()
        raise HTTPException(status_code=502, detail="Could not verify payment with provider") from exc

    if str(order.paymentStatus or "").lower() == "paid":
        # Already finalized — idempotent success (same or missing payment id).
        if order.razorpayPaymentId and str(order.razorpayPaymentId) != str(rz_payment_id):
            await _auto_refund_razorpay_payment(
                rz_payment_id,
                reason="duplicate_payment_already_paid",
            )
            return {"success": True, "order": remap_order(order), "duplicateRefunded": True}
        await apply_order_commitments(order)
        return {"success": True, "order": remap_order(order)}
    if str(order.paymentStatus or "").lower() in REFUNDED_LIKE:
        raise HTTPException(status_code=409, detail=_refund_message(order))

    pay_status = str(payment.get("status") or "").lower()
    if pay_status in AWAITING_CAPTURE:
        # Approved but not captured yet: not a failure. The page asks /status
        # until the webhook (or /status itself) settles it.
        return payment_pending_response()
    if pay_status != "captured":
        txn.status = "failed"
        txn.failureReason = f"Unexpected payment status: {pay_status}"
        await txn.save()
        raise HTTPException(status_code=400, detail=f"Payment not captured (status={pay_status})")

    if not await _prepare_magic_payment(order, txn, payment, rz_order_id):
        raise HTTPException(
            status_code=400,
            detail="Payment amount does not match the order. It is being refunded.",
        )

    amount = int(payment.get("amount") or 0)
    if amount != int(txn.amountInPaise or 0):
        txn.status = "failed"
        txn.failureReason = f"Amount mismatch: razorpay={amount} txn={txn.amountInPaise}"
        await txn.save()
        raise HTTPException(status_code=400, detail="Payment amount does not match order")

    payment_order_id = payment.get("order_id")
    if payment_order_id and str(payment_order_id) != str(rz_order_id):
        txn.status = "failed"
        txn.failureReason = "Payment order id mismatch"
        await txn.save()
        raise HTTPException(status_code=400, detail="Payment does not belong to this Razorpay order")

    txn.status = "paid"
    txn.razorpayPaymentId = rz_payment_id
    txn.updatedAt = datetime.utcnow()
    await txn.save()

    await _finalize_paid_order(order, rz_payment_id=rz_payment_id, payment=payment, user=user)
    return {"success": True, "order": remap_order(order)}


_REFUND_COPY = {
    "stock_unavailable_at_capture": "The item sold out before your payment came through",
    "stock_commit_failed": "We couldn't reserve your item",
    "magic_amount_mismatch": "The amount paid didn't match the order total",
    "duplicate_payment_already_paid": "This order was already paid",
    "duplicate_payment_race": "This order was already paid",
}


def _refund_message(order: Order) -> str:
    details = order.transactionDetails or {}
    reason = str(details.get("refundReason") or details.get("autoRefundReason") or "")
    why = _REFUND_COPY.get(reason, "We couldn't complete this order")
    if str(order.paymentStatus or "").lower() == "refund_pending":
        return f"{why}. Your refund is being processed; our team will make sure it reaches you."
    return f"{why}, so your payment has been refunded. It reaches your account in 5–7 working days."


def _status_reply(order: Order) -> dict:
    status = str(order.paymentStatus or "").lower()
    if status == "paid":
        return {"state": "paid", "order": payment_receipt(order)}
    if status in REFUNDED_LIKE:
        return {"state": "refunded", "message": _refund_message(order), "order": payment_receipt(order)}
    return {"state": "pending", "order": payment_receipt(order)}


async def settle_captured_payment(order: Order, txn: PaymentTransaction, payment: dict, rz_order_id: str) -> None:
    """Mark a captured Razorpay payment paid on our side, as verify/webhook would.

    Raises HTTPException when the payment can't be accepted (amount mismatch,
    stock gone); those paths refund and record why on the order.
    """
    if not await _prepare_magic_payment(order, txn, payment, rz_order_id):
        raise HTTPException(status_code=400, detail="Payment amount does not match the order. It is being refunded.")
    amount = int(payment.get("amount") or 0)
    if amount != int(txn.amountInPaise or 0):
        txn.status = "failed"
        txn.failureReason = f"Amount mismatch: razorpay={amount} txn={txn.amountInPaise}"
        txn.updatedAt = datetime.utcnow()
        await txn.save()
        raise HTTPException(status_code=400, detail="Payment amount does not match order")
    txn.status = "paid"
    txn.razorpayPaymentId = str(payment.get("id") or "")
    txn.updatedAt = datetime.utcnow()
    await txn.save()
    user = await User.get(order.customerId) if order.customerId else None
    await _finalize_paid_order(order, rz_payment_id=str(payment.get("id") or ""), payment=payment, user=user)


def _razorpay_order_payments(rz_order_id: str, key_id: str, key_secret: str) -> list[dict]:
    import razorpay

    res = razorpay.Client(auth=(key_id, key_secret)).order.payments(rz_order_id) or {}
    items = res.get("items") if isinstance(res, dict) else None
    return [p for p in (items or []) if isinstance(p, dict)]


@router.post("/status")
async def payment_status(
    body: dict,
    _: None = Depends(rate_limit_dependency("pay-status", limit=60)),
):
    """Where a checkout's payment stands, asking Razorpay directly.

    The page calls this when verify failed, never ran (tab reloaded during a
    UPI app switch), or said "pending". A captured payment the webhook hasn't
    settled yet is settled here. No login: the local order id plus a Razorpay
    order id opened for it are the proof, and the reply carries no address.
    """
    local_order_id = str(body.get("localOrderId") or body.get("orderId") or "")
    rz_order_id = str(body.get("razorpayOrderId") or body.get("razorpay_order_id") or "")
    if not ObjectId.is_valid(local_order_id) or not rz_order_id:
        raise HTTPException(status_code=400, detail="localOrderId and razorpayOrderId required")
    order = await Order.get(ObjectId(local_order_id))
    txn = (
        await PaymentTransaction.find_one(
            PaymentTransaction.razorpayOrderId == rz_order_id, PaymentTransaction.orderId == order.id
        )
        if order
        else None
    )
    if not order or not txn:
        raise HTTPException(status_code=404, detail="Payment not found")

    reply = _status_reply(order)
    if reply["state"] != "pending":
        return reply

    key_id, key_secret = await _get_razorpay_creds()
    try:
        rz_payments = _razorpay_order_payments(rz_order_id, key_id, key_secret)
    except Exception as exc:  # noqa: BLE001 — provider hiccup: the page asks again
        print(f"[Payment] status: Razorpay lookup failed for {rz_order_id}: {exc}")
        return reply

    captured = next((p for p in rz_payments if str(p.get("status") or "").lower() == "captured"), None)
    if captured is None:
        if any(str(p.get("status") or "").lower() in AWAITING_CAPTURE for p in rz_payments):
            reply["paymentSeen"] = True
        return reply

    try:
        await settle_captured_payment(order, txn, captured, rz_order_id)
    except HTTPException as exc:
        print(f"[Payment] status: could not settle {captured.get('id')} for {order.id}: {exc.detail}")
        refreshed = await Order.get(order.id) or order
        settled = _status_reply(refreshed)
        if settled["state"] == "pending":
            return {"state": "failed", "message": str(exc.detail), "order": payment_receipt(refreshed)}
        return settled
    return _status_reply(await Order.get(order.id) or order)


async def _order_from_webhook_payload(payload: dict) -> Order | None:
    payment = (((payload.get("payload") or {}).get("payment") or {}).get("entity") or {})
    order_ent = (((payload.get("payload") or {}).get("order") or {}).get("entity") or {})
    rz_order_id = payment.get("order_id") or order_ent.get("id")
    if not rz_order_id:
        return None
    txn = await PaymentTransaction.find_one(PaymentTransaction.razorpayOrderId == rz_order_id)
    if txn and ObjectId.is_valid(str(txn.orderId)):
        return await Order.get(txn.orderId)
    return await Order.find_one(Order.razorpayOrderId == rz_order_id)


@router.post("/webhook")
async def razorpay_webhook(
    request: Request,
    _: None = Depends(rate_limit_dependency("webhook", limit=120)),
):
    body = await request.body()
    signature = request.headers.get("x-razorpay-signature", "")
    secret = razorpay_cfg.webhook_secret()
    if not secret:
        raise HTTPException(status_code=503, detail="Razorpay webhook secret is required")
    expected = hmac.new(str(secret).encode("utf-8"), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=400, detail="Invalid webhook signature")

    payload = json.loads(body.decode("utf-8") or "{}")
    event = payload.get("event")
    payment = (((payload.get("payload") or {}).get("payment") or {}).get("entity") or {})
    rz_order_id = payment.get("order_id")
    rz_payment_id = payment.get("id")

    order = await _order_from_webhook_payload(payload)

    if event == "payment.captured" and rz_order_id:
        txn = await PaymentTransaction.find_one(PaymentTransaction.razorpayOrderId == rz_order_id)
        if not txn:
            raise HTTPException(status_code=400, detail="Unknown Razorpay order for webhook")
        # Refused Magic Checkout payments are refunded; acknowledge so Razorpay stops retrying.
        if order and not await _prepare_magic_payment(order, txn, payment, rz_order_id):
            return {"status": "ok"}
        if payment.get("amount") is not None:
            if int(payment.get("amount") or 0) != int(txn.amountInPaise or 0):
                raise HTTPException(status_code=400, detail="Webhook payment amount does not match transaction")
        txn.status = "paid"
        txn.razorpayPaymentId = rz_payment_id
        txn.webhookPayload = payload
        txn.updatedAt = datetime.utcnow()
        await txn.save()
        if order and order.paymentStatus != "paid":
            user = await User.get(order.customerId) if order.customerId else None
            await _finalize_paid_order(order, rz_payment_id=rz_payment_id, payment=payment, user=user)
        elif order and order.paymentStatus == "paid":
            if pay_instrument.apply_instrument_to_order(order, payment):
                await order.save()
            try:
                from app.services import erp_ops

                await erp_ops.ensure_order_invoice_safe(order, context="webhook_already_paid")
            except Exception:
                pass
        if order:
            await apply_order_commitments(order)

    return {"status": "ok"}

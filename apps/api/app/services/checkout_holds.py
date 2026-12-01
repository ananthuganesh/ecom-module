"""Limits on how much stock unpaid checkouts can hold.

Opening checkout holds stock until payment or the reserve TTL. Without limits,
one shopper (or a script) could open many checkouts and make sizes look sold
out to everyone else. So:

- each shopper (account, or guest browser) keeps one open hold: starting a new
  checkout releases their older ones;
- one IP can hold at most MAX_OPEN_HOLDS_PER_IP checkouts at a time;
- each line is capped at MAX_QTY_PER_LINE pieces, matching the cart's limit.
"""

from __future__ import annotations

import ipaddress
import logging
import os
from datetime import datetime, timedelta
from typing import Any

from fastapi import HTTPException

from app.documents import Order

logger = logging.getLogger(__name__)

MAX_QTY_PER_LINE = 5
DEFAULT_MAX_OPEN_HOLDS_PER_IP = 5


def max_open_holds_per_ip() -> int:
    raw = (os.environ.get("MAX_OPEN_HOLDS_PER_IP") or "").strip()
    try:
        value = int(raw) if raw else DEFAULT_MAX_OPEN_HOLDS_PER_IP
    except (TypeError, ValueError):
        value = DEFAULT_MAX_OPEN_HOLDS_PER_IP
    return max(1, value)


def _open_hold_query(since: datetime) -> dict[str, Any]:
    """Unpaid online orders whose stock is still held."""
    return {
        "status": "order placed",
        "paymentStatus": "pending",
        "paymentMethod": {"$ne": "cod"},
        "createdAt": {"$gte": since},
        "transactionDetails.stockReserved": True,
        "transactionDetails.stockApplied": {"$nin": [True]},
        "transactionDetails.stockReleased": {"$nin": [True]},
    }


def _hold_window_start() -> datetime:
    from app.services.stock_reserve_sweeper import stock_reserve_ttl_minutes

    return datetime.utcnow() - timedelta(minutes=stock_reserve_ttl_minutes())


def hold_ip(ip: str | None) -> str | None:
    """The IP to count holds against, or None when it can't tell shoppers apart.

    Behind a proxy without TRUST_PROXY every request comes from the proxy's
    private address; counting that would make all shoppers share one cap.
    """
    try:
        parsed = ipaddress.ip_address(str(ip or "").strip())
    except ValueError:
        return None
    if parsed.is_private or parsed.is_loopback or parsed.is_link_local or parsed.is_reserved:
        return None
    return str(parsed)


async def enforce_ip_hold_cap(ip: str | None) -> None:
    """Refuse a new hold when this IP already holds too many checkouts."""
    if not ip:
        return
    query = {**_open_hold_query(_hold_window_start()), "transactionDetails.holdIp": ip}
    held = await Order.get_pymongo_collection().count_documents(query, limit=max_open_holds_per_ip())
    if held >= max_open_holds_per_ip():
        raise HTTPException(
            status_code=429,
            detail="Too many checkouts are open from this network. Finish one, or try again in a few minutes.",
        )


async def release_shopper_holds(*, customer_id: Any = None, guest_id: str = "") -> int:
    """Release this shopper's open holds before they start another checkout.

    A payment that still lands on a released order is handled at capture:
    the stock is held again, or the payment is refunded if it sold meanwhile.
    """
    if customer_id is not None:
        owner: dict[str, Any] = {"customerId": customer_id}
    elif guest_id:
        owner = {"customerId": None, "transactionDetails.guestId": guest_id}
    else:
        return 0

    from app.services.order_abandon import mark_order_abandoned
    from app.services.stock import release_order_stock

    orders = await Order.find({**_open_hold_query(_hold_window_start()), **owner}).limit(20).to_list()
    released = 0
    for order in orders:
        try:
            if await release_order_stock(order):
                released += 1
            await mark_order_abandoned(order, reason="superseded_by_new_checkout", release_stock=False)
        except Exception as exc:  # noqa: BLE001 — a stuck old hold must not block the new checkout
            logger.warning("Could not release superseded hold %s: %s", order.id, exc)
    return released

"""Limits on stock held by unpaid checkouts: TTL, one hold per shopper, IP cap,
per-line quantity cap, and the held count the storefront shows."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.documents import Order, Pricing, Product, Variant
from app.routers.orders import place_pending_order
from app.services import checkout_holds
from app.services.stock import release_order_stock
from app.services.stock_reserve_sweeper import (
    release_expired_stock_reservations,
    stock_reserve_ttl_minutes,
)
from app.services.store_settings import save_payment_methods


@pytest.fixture(autouse=True)
def _no_proxy(monkeypatch):
    # Tests set the client address directly; don't read forwarded headers.
    monkeypatch.delenv("TRUST_PROXY", raising=False)
    monkeypatch.delenv("STOCK_RESERVE_TTL_MINUTES", raising=False)
    monkeypatch.delenv("MAX_OPEN_HOLDS_PER_IP", raising=False)


def _request(ip: str | None = "49.37.10.20") -> Request:
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/payments/magic/start",
            "headers": [],
            "client": (ip, 443) if ip else None,
        }
    )


async def _tee(name: str = "Escape to Become", m: int = 1, l: int = 3) -> Product:
    product = Product(
        productName=name,
        totalStock=m + l,
        pricing=Pricing(sellingPrice=999),
        variants=[
            Variant(size="M", quantity=m, sku=f"{name[:3].upper()}-M"),
            Variant(size="L", quantity=l, sku=f"{name[:3].upper()}-L"),
        ],
    )
    await product.insert()
    return product


async def _checkout(items, *, guest="guest_a", ip="49.37.10.20") -> Order:
    body = {"orderItems": items, "checkoutMode": "magic", "paymentMethod": "razorpay", "guestId": guest}
    return await place_pending_order(body, None, _request(ip))


def _line(product: Product, size: str = "M", qty: int = 1) -> dict:
    return {"product": str(product.id), "size": size, "qty": qty}


@pytest.fixture
async def magic_on():
    await save_payment_methods({"razorpayMagic": True})


# ---------------------------------------------------------------- TTL


def test_reserve_ttl_defaults_to_twelve_minutes_and_reads_env(monkeypatch):
    assert stock_reserve_ttl_minutes() == 12
    monkeypatch.setenv("STOCK_RESERVE_TTL_MINUTES", "15")
    assert stock_reserve_ttl_minutes() == 15
    monkeypatch.setenv("STOCK_RESERVE_TTL_MINUTES", "1")
    assert stock_reserve_ttl_minutes() == 5  # floor: UPI apps need a few minutes
    monkeypatch.setenv("STOCK_RESERVE_TTL_MINUTES", "junk")
    assert stock_reserve_ttl_minutes() == 12


@pytest.mark.usefixtures("db", "magic_on")
async def test_sweeper_frees_a_hold_after_the_ttl_not_before():
    product = await _tee()
    order = await _checkout([_line(product)])

    await release_expired_stock_reservations()
    assert (await Product.get(product.id)).variants[0].quantity == 0

    stale = (datetime.utcnow() - timedelta(minutes=13)).isoformat()
    await Order.get_pymongo_collection().update_one(
        {"_id": order.id},
        {"$set": {"createdAt": datetime.utcnow() - timedelta(minutes=13), "transactionDetails.reservedAt": stale}},
    )
    result = await release_expired_stock_reservations()
    assert result["released"] == 1
    fresh = await Product.get(product.id)
    assert fresh.variants[0].quantity == 1
    assert fresh.variants[0].held == 0
    assert (await Order.get(order.id)).status == "abandoned"


# ---------------------------------------------------------------- one hold per shopper


@pytest.mark.usefixtures("db", "magic_on")
async def test_a_new_checkout_frees_the_shoppers_older_hold():
    """Changing the cart used to fail: the old checkout still held the last M."""
    tee = await _tee()
    cap = await _tee("Indian Elephant")
    first = await _checkout([_line(tee)])

    second = await _checkout([_line(tee), _line(cap, "L")])

    old = await Order.get(first.id)
    assert old.status == "abandoned"
    assert old.transactionDetails["stockReleased"] is True
    assert old.transactionDetails["abandonedReason"] == "superseded_by_new_checkout"
    assert second.transactionDetails["stockReserved"] is True
    assert (await Product.get(tee.id)).variants[0].held == 1


@pytest.mark.usefixtures("db", "magic_on")
async def test_another_shoppers_hold_is_left_alone():
    tee = await _tee()
    mine = await _checkout([_line(tee)], guest="guest_a")

    with pytest.raises(HTTPException) as exc:
        await _checkout([_line(tee)], guest="guest_b")
    assert exc.value.status_code == 400
    assert (await Order.get(mine.id)).status == "order placed"


@pytest.mark.usefixtures("db", "magic_on")
async def test_a_paid_order_is_never_released_as_superseded():
    tee = await _tee(l=5)
    paid = await _checkout([_line(tee, "L")])
    await Order.get_pymongo_collection().update_one(
        {"_id": paid.id}, {"$set": {"paymentStatus": "paid", "transactionDetails.paymentStatus": "paid"}}
    )

    await _checkout([_line(tee, "L")])

    kept = await Order.get(paid.id)
    assert kept.status == "order placed"
    assert not kept.transactionDetails.get("stockReleased")


# ---------------------------------------------------------------- IP cap


@pytest.mark.usefixtures("db", "magic_on")
async def test_one_ip_can_hold_only_a_few_checkouts(monkeypatch):
    monkeypatch.setenv("MAX_OPEN_HOLDS_PER_IP", "2")
    tee = await _tee(l=10)
    await _checkout([_line(tee, "L")], guest="bot_1")
    await _checkout([_line(tee, "L")], guest="bot_2")

    with pytest.raises(HTTPException) as exc:
        await _checkout([_line(tee, "L")], guest="bot_3")
    assert exc.value.status_code == 429

    # A different network is unaffected.
    await _checkout([_line(tee, "L")], guest="someone", ip="103.21.4.9")


@pytest.mark.usefixtures("db", "magic_on")
async def test_released_holds_stop_counting_toward_the_ip_cap(monkeypatch):
    monkeypatch.setenv("MAX_OPEN_HOLDS_PER_IP", "1")
    tee = await _tee(l=10)
    first = await _checkout([_line(tee, "L")], guest="g1")
    await release_order_stock(first)

    await _checkout([_line(tee, "L")], guest="g2")


@pytest.mark.usefixtures("db", "magic_on")
async def test_a_private_proxy_address_is_never_capped(monkeypatch):
    """Without TRUST_PROXY every shopper arrives from the proxy's address."""
    monkeypatch.setenv("MAX_OPEN_HOLDS_PER_IP", "1")
    tee = await _tee(l=10)
    for n in range(3):
        order = await _checkout([_line(tee, "L")], guest=f"g{n}", ip="172.18.0.3")
        assert "holdIp" not in order.transactionDetails


def test_hold_ip_only_counts_public_addresses():
    assert checkout_holds.hold_ip("49.37.10.20") == "49.37.10.20"
    assert checkout_holds.hold_ip("2401:4900:1c3a::1") == "2401:4900:1c3a::1"
    for ip in ("10.0.0.5", "127.0.0.1", "172.18.0.3", "unknown", "", None):
        assert checkout_holds.hold_ip(ip) is None


# ---------------------------------------------------------------- quantity cap


@pytest.mark.usefixtures("db", "magic_on")
async def test_each_line_is_capped_at_five_pieces():
    tee = await _tee(l=20)
    await _checkout([_line(tee, "L", 5)], guest="g5")
    for qty in (6, 50, "lots"):
        with pytest.raises(HTTPException) as exc:
            await _checkout([_line(tee, "L", qty)], guest=f"g_{qty}")
        assert exc.value.status_code == 400


# ---------------------------------------------------------------- held count


@pytest.mark.usefixtures("db", "magic_on")
async def test_held_units_are_shown_on_the_product_until_released():
    tee = await _tee(m=1, l=3)
    order = await _checkout([_line(tee, "M"), _line(tee, "L", 2)])

    held = await Product.get(tee.id)
    by_size = {v.size: v for v in held.variants}
    assert (by_size["M"].quantity, by_size["M"].held) == (0, 1)
    assert (by_size["L"].quantity, by_size["L"].held) == (1, 2)
    assert held.heldStock == 3

    await release_order_stock(order)
    freed = await Product.get(tee.id)
    assert [(v.size, v.quantity, v.held) for v in freed.variants] == [("M", 1, 0), ("L", 3, 0)]
    assert freed.heldStock == 0

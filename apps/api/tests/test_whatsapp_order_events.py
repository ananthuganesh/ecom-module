"""WhatsApp order updates: once per order+event, gated by preferences."""

from __future__ import annotations

import pytest

from app.documents import Order, WhatsAppMessage
from app.services import whatsapp as wa
from app.services import whatsapp_notify


async def _order(**fields) -> Order:
    fields.setdefault("orderNumber", "UA1042")
    fields.setdefault("shippingAddress", {"name": "Asha Rao", "phone": "+91 98765 43210"})
    order = Order(finalPrice=1499, awb="7X1234567", **fields)
    await order.insert()
    return order


@pytest.mark.usefixtures("db")
async def test_each_event_sends_once_with_its_params(wa_graph):
    order = await _order()
    first = await whatsapp_notify.notify_order_event_once("SHIPPED", order)
    again = await whatsapp_notify.notify_order_event_once("SHIPPED", order)
    delivered = await whatsapp_notify.notify_order_event_once("DELIVERED", order)

    assert first["ok"] and delivered["ok"]
    assert again == {"skipped": True, "reason": "already_sent"}
    shipped = wa_graph.sends[0]
    assert shipped["to"] == "919876543210"
    assert shipped["template"]["name"] == "order_shipped"
    body = shipped["template"]["components"][0]["parameters"]
    assert [p["text"] for p in body] == ["Asha", "UA1042", "7X1234567"]
    rows = await WhatsAppMessage.find(WhatsAppMessage.orderId == order.id).to_list()
    assert sorted(r.event for r in rows) == ["DELIVERED", "SHIPPED"]


@pytest.mark.usefixtures("db")
async def test_url_button_gets_the_order_id_when_the_template_has_one(wa_graph):
    wa_graph.templates = [
        {
            "name": "order_confirmed",
            "language": "en",
            "components": [
                {"type": "BODY", "text": "Hi {{1}}, order {{2}} for ₹{{3}} is confirmed."},
                {"type": "BUTTONS", "buttons": [{"type": "URL", "text": "View order", "url": "https://urbanaana.com/account/orders/{{1}}"}]},
            ],
        }
    ]
    order = await _order()
    await whatsapp_notify.notify_order_event_once("CONFIRMED", order)
    comps = wa_graph.sends[0]["template"]["components"]
    assert [p["text"] for p in comps[0]["parameters"]] == ["Asha", "UA1042", "1,499"]
    assert comps[1]["parameters"][0]["text"] == str(order.id)


@pytest.mark.usefixtures("db")
async def test_disabled_event_or_missing_phone_is_skipped(wa_graph):
    await wa.save_prefs({"orders": {"CANCELLED": {"enabled": False}}})
    order = await _order()
    assert (await whatsapp_notify.notify_order_event_once("CANCELLED", order))["reason"] == "disabled"

    no_phone = await _order(orderNumber="UA1043", shippingAddress={"name": "X"})
    assert (await whatsapp_notify.notify_order_event_once("SHIPPED", no_phone))["reason"] == "no_phone"
    assert wa_graph.sends == []


@pytest.mark.usefixtures("db")
async def test_not_configured_is_a_quiet_skip():
    order = await _order()
    assert (await whatsapp_notify.notify_order_event_once("SHIPPED", order))["reason"] == "not_configured"

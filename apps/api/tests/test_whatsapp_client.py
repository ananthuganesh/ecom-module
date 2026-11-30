"""WhatsApp Cloud API client: phone normalization, template components, tracked sends."""

from __future__ import annotations

import pytest

from app.documents import User, WhatsAppMessage
from app.services import whatsapp as wa

ABANDONED_TEMPLATE = {
    "name": "abandoned_cart",
    "language": "en",
    "status": "APPROVED",
    "category": "MARKETING",
    "components": [
        {"type": "HEADER", "format": "IMAGE"},
        {"type": "BODY", "text": "Hi {{1}}, your {{2}} worth ₹{{3}} are waiting."},
        {
            "type": "BUTTONS",
            "buttons": [
                {"type": "QUICK_REPLY", "text": "Stop promotions"},
                {"type": "URL", "text": "Complete order", "url": "https://urbanaana.com/cart/recover?token={{1}}"},
            ],
        },
    ],
}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("9876543210", "919876543210"),
        ("+91 98765 43210", "919876543210"),
        ("09876543210", "919876543210"),
        ("919876543210", "919876543210"),
        ("0044 7700 900123", "447700900123"),
        ("12345", None),
        ("", None),
        (None, None),
    ],
)
def test_normalize_phone(raw, expected):
    assert wa.normalize_phone(raw) == expected


def test_components_follow_the_synced_template():
    comps = wa.build_components(
        ABANDONED_TEMPLATE,
        body_params=["Asha", "2 pieces", "1,998", "extra ignored"],
        header_media_url="https://cdn.example.com/tee.jpg",
        button_suffix="tok123",
    )
    assert comps[0] == {"type": "header", "parameters": [{"type": "image", "image": {"link": "https://cdn.example.com/tee.jpg"}}]}
    assert [p["text"] for p in comps[1]["parameters"]] == ["Asha", "2 pieces", "1,998"]
    # The URL button is the second button, so index 1.
    assert comps[2] == {"type": "button", "sub_type": "url", "index": "1", "parameters": [{"type": "text", "text": "tok123"}]}


def test_named_parameters_and_cleaning():
    template = {
        "parameter_format": "NAMED",
        "components": [{"type": "BODY", "text": "Hey {{first_name}}, {{offer}} today"}],
    }
    comps = wa.build_components(template, body_params=["Asha\nRao", ""], button_suffix="x")
    assert comps == [
        {
            "type": "body",
            "parameters": [
                {"type": "text", "text": "Asha Rao", "parameter_name": "first_name"},
                {"type": "text", "text": "-", "parameter_name": "offer"},
            ],
        }
    ]  # no button: the template has none


def test_unknown_template_sends_body_only():
    comps = wa.build_components(None, body_params=["a"], header_media_url="https://x/y.jpg", button_suffix="t")
    assert comps == [{"type": "body", "parameters": [{"type": "text", "text": "a"}]}]


async def test_send_template_payload_and_error_parsing(wa_graph):
    ok = await wa.send_template("98765 43210", "order_shipped", "en", [{"type": "body", "parameters": []}])
    assert ok == {"ok": True, "wamid": "wamid.test1", "to": "919876543210"}
    sent = wa_graph.sends[0]
    assert sent["to"] == "919876543210"
    assert sent["template"]["name"] == "order_shipped"
    assert wa_graph.calls[0]["path"] == "1234567890/messages"

    wa_graph.responses.append(
        (400, {"error": {"code": 132001, "message": "(#132001) Template name does not exist", "error_data": {"details": "template name (x) does not exist in en"}}})
    )
    bad = await wa.send_template("9876543210", "x", "en")
    assert bad["ok"] is False and bad["code"] == 132001
    assert "does not exist" in bad["error"]


async def test_send_template_needs_configuration():
    assert (await wa.send_template("9876543210", "x", "en")) == {"skipped": True, "reason": "not_configured"}


@pytest.mark.usefixtures("db")
async def test_tracked_send_claims_once_and_releases_on_failure(wa_graph):
    first = await wa.send_tracked(phone="9876543210", template="t", language="en", components=None, kind="order", dedupe_key="order:1:SHIPPED")
    again = await wa.send_tracked(phone="9876543210", template="t", language="en", components=None, kind="order", dedupe_key="order:1:SHIPPED")
    assert first["ok"] is True
    assert again == {"skipped": True, "reason": "already_sent"}
    row = await WhatsAppMessage.find_one(WhatsAppMessage.wamid == first["wamid"])
    assert row.status == "sent" and row.kind == "order"

    wa_graph.responses.append((500, {"error": {"code": 131000, "message": "Something went wrong"}}))
    failed = await wa.send_tracked(phone="9876543210", template="t", language="en", components=None, kind="order", dedupe_key="order:2:SHIPPED")
    retry = await wa.send_tracked(phone="9876543210", template="t", language="en", components=None, kind="order", dedupe_key="order:2:SHIPPED")
    assert failed["ok"] is False and retry["ok"] is True
    assert await WhatsAppMessage.find(WhatsAppMessage.status == "failed").count() == 1


@pytest.mark.usefixtures("db")
async def test_opt_out_mirrors_onto_users_stored_in_any_format():
    a = User(name="A", phone="+91 98765 43210")
    b = User(name="B", phone="9876543210")
    other = User(name="C", phone="9000000000")
    for u in (a, b, other):
        await u.insert()

    await wa.set_opt_out("919876543210", True, source="keyword")
    assert await wa.is_opted_out("9876543210")
    assert (await User.get(a.id)).whatsappSubscribed is False
    assert (await User.get(b.id)).whatsappSubscribed is False
    assert (await User.get(other.id)).whatsappSubscribed is True

    await wa.set_opt_out("9876543210", False, source="keyword")
    assert not await wa.is_opted_out("9876543210")
    assert (await User.get(a.id)).whatsappSubscribed is True


@pytest.mark.usefixtures("db")
async def test_prefs_are_validated():
    saved = await wa.save_prefs(
        {"abandoned": {"minutes": 99999, "template": "Bad Name!"}, "orders": {"SHIPPED": {"enabled": False, "language": "en_US"}}}
    )
    assert saved["abandoned"]["minutes"] == 24 * 60
    assert saved["abandoned"]["template"] == "abandoned_cart"
    assert saved["orders"]["SHIPPED"] == {"enabled": False, "template": "order_shipped", "language": "en_US"}
    assert (await wa.get_prefs()) == saved

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.documents import AbandonedCheckout
from app.services import abandoned_recovery
from app.services import email_resend


@pytest.fixture
def emails(monkeypatch):
    sent: list[str] = []

    async def _send(checkout, *, cart_link, user=None):
        sent.append(cart_link)
        return {"ok": True}

    monkeypatch.setattr(email_resend, "_resend_api_key", lambda: "re_test")
    monkeypatch.setattr(email_resend, "notify_abandoned_cart_email", _send)
    return sent


async def _checkout(**fields) -> AbandonedCheckout:
    doc = AbandonedCheckout(
        status="abandoned",
        items=[{"name": "Tee"}],
        totalAmount=999,
        customerDetails=fields.pop("details", {"email": "asha@gmail.com"}),
        lastActivityAt=datetime.utcnow() - timedelta(minutes=fields.pop("idle", 30)),
        **fields,
    )
    await doc.insert()
    return doc


@pytest.mark.usefixtures("db")
async def test_idle_checkout_gets_one_recovery_email(emails):
    doc = await _checkout()
    first = await abandoned_recovery.process_due_abandoned_recoveries()
    second = await abandoned_recovery.process_due_abandoned_recoveries()

    assert first["sent"] == 1 and second["sent"] == 0
    assert len(emails) == 1 and "/cart/recover?token=" in emails[0]
    stored = await AbandonedCheckout.get(doc.id)
    assert stored.recoverySentAt is not None
    assert "emailSentAt" in stored.recoveryLastResult


@pytest.mark.usefixtures("db")
async def test_recent_or_emailless_checkouts_are_left_alone(emails):
    await _checkout(idle=2)
    await _checkout(details={"phone": "9876543210"})
    result = await abandoned_recovery.process_due_abandoned_recoveries()
    assert result["sent"] == 0
    assert emails == []


@pytest.mark.usefixtures("db")
async def test_without_resend_nothing_runs(monkeypatch):
    monkeypatch.setattr(email_resend, "_resend_api_key", lambda: "")
    assert (await abandoned_recovery.process_due_abandoned_recoveries())["skipped"] is True


# --------------------------------------------------------------- WhatsApp channel

from app.documents import WhatsAppMessage  # noqa: E402
from app.services import whatsapp  # noqa: E402


@pytest.mark.usefixtures("db")
async def test_whatsapp_and_email_both_go_out(emails, wa_graph):
    doc = await _checkout(details={"email": "asha@gmail.com", "phone": "9876543210", "name": "Asha Rao"})
    result = await abandoned_recovery.process_due_abandoned_recoveries()

    assert result["sent"] == 1 and len(emails) == 1
    stored = await AbandonedCheckout.get(doc.id)
    assert "emailSentAt" in stored.recoveryLastResult and "whatsappSentAt" in stored.recoveryLastResult
    send = wa_graph.sends[0]
    assert send["to"] == "919876543210" and send["template"]["name"] == "abandoned_cart"
    assert [p["text"] for p in send["template"]["components"][0]["parameters"]] == ["Asha", "1 piece", "999"]
    row = await WhatsAppMessage.find_one(WhatsAppMessage.checkoutId == doc.id)
    assert row.kind == "abandoned" and row.status == "sent"


@pytest.mark.usefixtures("db")
async def test_phone_only_checkout_recovers_over_whatsapp(wa_graph, monkeypatch):
    monkeypatch.setattr(email_resend, "_resend_api_key", lambda: "")
    wa_graph.templates = [
        {
            "name": "abandoned_cart",
            "language": "en",
            "components": [
                {"type": "HEADER", "format": "IMAGE"},
                {"type": "BODY", "text": "Hi {{1}}, {{2}} worth ₹{{3}} are waiting"},
                {"type": "BUTTONS", "buttons": [{"type": "URL", "text": "Checkout", "url": "https://urbanaana.com/cart/recover?token={{1}}"}]},
            ],
        }
    ]
    doc = await _checkout(details={"phone": "9876543210"})
    result = await abandoned_recovery.process_due_abandoned_recoveries()

    assert result["sent"] == 1
    stored = await AbandonedCheckout.get(doc.id)
    comps = wa_graph.sends[0]["template"]["components"]
    assert comps[0]["parameters"][0]["image"]["link"].endswith("/urban/about-1.jpg")
    assert comps[2]["parameters"][0]["text"] == stored.recoveryToken


@pytest.mark.usefixtures("db")
async def test_opted_out_phone_still_gets_the_email(emails, wa_graph):
    await whatsapp.set_opt_out("9876543210", True, source="keyword")
    doc = await _checkout(details={"email": "asha@gmail.com", "phone": "9876543210"})
    result = await abandoned_recovery.process_due_abandoned_recoveries()

    assert result["sent"] == 1 and len(emails) == 1 and wa_graph.sends == []
    stored = await AbandonedCheckout.get(doc.id)
    assert stored.recoveryLastResult["whatsapp"] == {"skipped": True, "reason": "opted_out"}


@pytest.mark.usefixtures("db")
async def test_delay_comes_from_whatsapp_prefs(emails, wa_graph):
    await whatsapp.save_prefs({"abandoned": {"minutes": 60}})
    await _checkout(idle=30)
    assert (await abandoned_recovery.process_due_abandoned_recoveries())["sent"] == 0

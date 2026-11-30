"""WhatsApp webhook: handshake, signature, forward-only statuses, inbound opt-out."""

from __future__ import annotations

import hashlib
import hmac
import json

import pytest
from httpx import ASGITransport, AsyncClient

from app.documents import User, WhatsAppCampaign, WhatsAppContact, WhatsAppMessage
from app.main import create_app

SECRET = "wa-app-secret"


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=create_app(with_lifespan=False)), base_url="http://test")


def _signed(payload: dict, secret: str = SECRET) -> tuple[bytes, dict]:
    body = json.dumps(payload).encode()
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return body, {"x-hub-signature-256": f"sha256={sig}", "content-type": "application/json"}


def _envelope(*, statuses=None, messages=None, contacts=None) -> dict:
    value = {"messaging_product": "whatsapp", "metadata": {"phone_number_id": "1234567890"}}
    if statuses:
        value["statuses"] = statuses
    if messages:
        value["messages"] = messages
    if contacts:
        value["contacts"] = contacts
    return {"object": "whatsapp_business_account", "entry": [{"id": "999", "changes": [{"field": "messages", "value": value}]}]}


def _status(wamid: str, status: str, ts: int = 1764400000, **extra) -> dict:
    return {"id": wamid, "status": status, "timestamp": str(ts), "recipient_id": "919876543210", **extra}


def _text(wamid: str, body: str, sender: str = "919876543210") -> dict:
    return {"from": sender, "id": wamid, "timestamp": "1764400000", "type": "text", "text": {"body": body}}


async def _post(client: AsyncClient, payload: dict):
    body, headers = _signed(payload)
    return await client.post("/api/whatsapp/webhook", content=body, headers=headers)


@pytest.mark.usefixtures("db", "wa_graph")
async def test_handshake_echoes_challenge_only_for_the_right_token():
    async with _client() as client:
        ok = await client.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "wa-verify-token", "hub.challenge": "1158201444"})
        bad = await client.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "1"})
    assert ok.status_code == 200 and ok.text == "1158201444"
    assert bad.status_code == 403


@pytest.mark.usefixtures("db", "wa_graph")
async def test_unsigned_or_forged_posts_are_rejected():
    payload = _envelope(messages=[_text("wamid.in1", "STOP")])
    async with _client() as client:
        body, _ = _signed(payload)
        missing = await client.post("/api/whatsapp/webhook", content=body)
        forged_body, forged_headers = _signed(payload, secret="wrong")
        forged = await client.post("/api/whatsapp/webhook", content=forged_body, headers=forged_headers)
    assert missing.status_code == 401 and forged.status_code == 401
    assert await WhatsAppMessage.find_all().count() == 0


@pytest.mark.usefixtures("db")
async def test_post_without_app_secret_is_refused():
    async with _client() as client:
        res = await _post(client, _envelope())
    assert res.status_code == 503


@pytest.mark.usefixtures("db", "wa_graph")
async def test_statuses_only_move_forward_and_count_once():
    campaign = WhatsAppCampaign(name="Diwali", templateName="diwali")
    await campaign.insert()
    row = WhatsAppMessage(phone="919876543210", kind="campaign", campaignId=campaign.id, wamid="wamid.out1", status="sent")
    await row.insert()

    async with _client() as client:
        # read arrives before delivered, then a retried delivered, then a stale sent.
        for status in ("read", "delivered", "delivered", "sent"):
            res = await _post(client, _envelope(statuses=[_status("wamid.out1", status)]))
            assert res.status_code == 200

    stored = await WhatsAppMessage.get(row.id)
    assert stored.status == "read"
    assert stored.deliveredAt is not None and stored.readAt is not None
    counts = (await WhatsAppCampaign.get(campaign.id)).counts
    assert counts["delivered"] == 1 and counts["read"] == 1


@pytest.mark.usefixtures("db", "wa_graph")
async def test_failed_status_records_error_and_131050_opts_out():
    row = WhatsAppMessage(phone="919876543210", kind="abandoned", wamid="wamid.out2", status="sent")
    await row.insert()
    failure = _status(
        "wamid.out2",
        "failed",
        errors=[{"code": 131050, "title": "User has stopped marketing messages", "error_data": {"details": "Unable to deliver"}}],
    )
    async with _client() as client:
        await _post(client, _envelope(statuses=[failure]))
        await _post(client, _envelope(statuses=[_status("wamid.out2", "delivered")]))

    stored = await WhatsAppMessage.get(row.id)
    assert stored.status == "failed" and stored.errorCode == 131050
    contact = await WhatsAppContact.find_one(WhatsAppContact.phone == "919876543210")
    assert contact.optedOut and contact.optOutSource == "meta_131050"


@pytest.mark.usefixtures("db", "wa_graph")
async def test_stop_and_start_keywords_toggle_subscription():
    user = User(name="Asha", phone="9876543210")
    await user.insert()
    contacts = [{"profile": {"name": "Asha R"}, "wa_id": "919876543210"}]

    async with _client() as client:
        await _post(client, _envelope(messages=[_text("wamid.in1", "  Stop ")], contacts=contacts))
        await _post(client, _envelope(messages=[_text("wamid.in1", "  Stop ")], contacts=contacts))  # Meta retry
    contact = await WhatsAppContact.find_one(WhatsAppContact.phone == "919876543210")
    assert contact.optedOut and contact.name == "Asha R" and contact.lastInboundText == "  Stop "
    assert (await User.get(user.id)).whatsappSubscribed is False
    assert await WhatsAppMessage.find(WhatsAppMessage.direction == "in").count() == 1

    async with _client() as client:
        await _post(client, _envelope(messages=[_text("wamid.in2", "START")]))
    assert not (await WhatsAppContact.find_one(WhatsAppContact.phone == "919876543210")).optedOut
    assert (await User.get(user.id)).whatsappSubscribed is True


@pytest.mark.usefixtures("db", "wa_graph")
async def test_stop_promotions_button_opts_out_but_other_replies_do_not():
    button = {
        "from": "919876543210",
        "id": "wamid.in3",
        "timestamp": "1764400000",
        "type": "button",
        "button": {"text": "Stop promotions", "payload": "Stop promotions"},
    }
    async with _client() as client:
        await _post(client, _envelope(messages=[_text("wamid.in4", "I want to cancel my order", sender="919000000000")]))
        await _post(client, _envelope(messages=[button]))
    assert (await WhatsAppContact.find_one(WhatsAppContact.phone == "919876543210")).optOutSource == "button"
    assert not (await WhatsAppContact.find_one(WhatsAppContact.phone == "919000000000")).optedOut

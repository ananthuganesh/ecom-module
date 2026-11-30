"""WhatsApp campaigns: audience rules, queued sending, cancel, rate-limit backoff."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient

from app.documents import AdminAccount, Order, Role, User, WhatsAppCampaign, WhatsAppMessage
from app.main import create_app
from app.security import create_access_token
from app.services import whatsapp as wa
from app.services import whatsapp_campaigns as svc


async def _user(name: str, phone: str | None, **fields) -> User:
    user = User(name=name, phone=phone, **fields)
    await user.insert()
    return user


async def _people() -> dict[str, User]:
    people = {
        "asha": await _user("Asha Rao", "9876543210"),
        "dupe": await _user("Asha Again", "+91 98765 43210"),  # same number, other format
        "ravi": await _user("Ravi", "9123456780"),
        "unsub": await _user("Unsub", "9000000001", whatsappSubscribed=False),
        "optout": await _user("Opted", "9000000002"),
        "nophone": await _user("No Phone", None),
        "staff": await _user("Staff", "9000000003", isAdmin=True),
    }
    await wa.set_opt_out("9000000002", True, source="keyword")
    return people


@pytest.mark.usefixtures("db")
async def test_audience_excludes_unsubscribed_opted_out_staff_and_duplicates():
    await _people()
    phones = sorted(r["phone"] for r in await svc.audience_recipients({"segment": "all"}))
    assert phones == ["919123456780", "919876543210"]


@pytest.mark.usefixtures("db")
async def test_an_unsubscribed_account_excludes_its_number_everywhere():
    await _user("Asha", "9876543210")
    await _user("Asha old account", "+91 98765 43210", whatsappSubscribed=False)
    assert await svc.audience_recipients({"segment": "all"}) == []


@pytest.mark.usefixtures("db")
async def test_order_segments():
    people = await _people()
    await Order(customerId=people["asha"].id, status="delivered", createdAt=datetime.utcnow() - timedelta(days=5)).insert()
    await Order(customerId=people["ravi"].id, status="cancelled").insert()

    def phones(rows):
        return [r["phone"] for r in rows]

    assert phones(await svc.audience_recipients({"segment": "ordered"})) == ["919876543210"]
    assert phones(await svc.audience_recipients({"segment": "never_ordered"})) == ["919123456780"]
    assert phones(await svc.audience_recipients({"segment": "ordered_within_days", "days": 30})) == ["919876543210"]
    assert phones(await svc.audience_recipients({"segment": "inactive_days", "days": 30})) == []
    assert phones(await svc.audience_recipients({"segment": "inactive_days", "days": 2})) == ["919876543210"]


async def _campaign(**fields) -> WhatsAppCampaign:
    campaign = WhatsAppCampaign(
        name="Drop 07",
        templateName="drop_launch",
        params=[{"source": "firstName"}, {"source": "static", "value": "DROP07"}],
        **fields,
    )
    await campaign.insert()
    return campaign


@pytest.mark.usefixtures("db")
async def test_start_queues_once_and_the_loop_sends_everything(wa_graph):
    await _people()
    campaign = await _campaign()
    await svc.start_campaign(campaign)
    await svc.start_campaign(await WhatsAppCampaign.get(campaign.id))  # restart is harmless
    assert await WhatsAppMessage.find(WhatsAppMessage.campaignId == campaign.id).count() == 2

    first = await svc.run_due_campaigns()
    done = await svc.run_due_campaigns()
    assert first["sent"] == 2 and done["sent"] == 0

    stored = await WhatsAppCampaign.get(campaign.id)
    assert stored.status == "completed"
    assert stored.counts["total"] == 2 and stored.counts["sent"] == 2
    bodies = sorted(tuple(p["text"] for p in s["template"]["components"][0]["parameters"]) for s in wa_graph.sends)
    assert bodies == [("Asha", "DROP07"), ("Ravi", "DROP07")]


@pytest.mark.usefixtures("db")
async def test_scheduled_campaign_starts_when_due(wa_graph):
    await _people()
    later = await _campaign(status="scheduled", scheduledAt=datetime.utcnow() + timedelta(hours=1))
    due = await _campaign(status="scheduled", scheduledAt=datetime.utcnow() - timedelta(minutes=1))
    await svc.run_due_campaigns()
    assert (await WhatsAppCampaign.get(later.id)).status == "scheduled"
    assert (await WhatsAppCampaign.get(due.id)).counts["sent"] == 2


@pytest.mark.usefixtures("db")
async def test_cancel_stops_queued_messages(wa_graph):
    await _people()
    campaign = await svc.start_campaign(await _campaign())
    await svc.cancel_campaign(campaign)
    await svc.run_due_campaigns()
    assert wa_graph.sends == []
    assert await WhatsAppMessage.find(WhatsAppMessage.campaignId == campaign.id, WhatsAppMessage.status == "cancelled").count() == 2


@pytest.mark.usefixtures("db")
async def test_rate_limit_pauses_and_keeps_rows_queued(wa_graph):
    await _people()
    campaign = await svc.start_campaign(await _campaign())
    wa_graph.responses = [(429, {"error": {"code": 130429, "message": "Rate limit hit"}})] * 2
    result = await svc.run_due_campaigns()
    assert result["sent"] == 0
    stored = await WhatsAppCampaign.get(campaign.id)
    assert stored.pausedUntil and stored.pausedUntil > datetime.utcnow()
    assert await WhatsAppMessage.find(WhatsAppMessage.campaignId == campaign.id, WhatsAppMessage.status == "queued").count() == 2

    await svc.run_due_campaigns()  # still paused: nothing more sent
    assert len(wa_graph.sends) == 2


@pytest.mark.usefixtures("db")
async def test_permanent_errors_fail_the_row(wa_graph):
    await _people()
    campaign = await svc.start_campaign(await _campaign())
    wa_graph.responses = [(400, {"error": {"code": 131026, "message": "Message undeliverable"}})]
    await svc.run_due_campaigns()
    stored = await WhatsAppCampaign.get(campaign.id)
    assert stored.counts["failed"] == 1 and stored.counts["sent"] == 1
    assert (await svc.campaign_failures(campaign.id))[0]["code"] == 131026


@pytest.mark.usefixtures("db")
async def test_admin_endpoints_need_marketing_permission(wa_graph):
    role = Role(name="Support", permissions=["admin.access", "orders.read"])
    await role.insert()
    staff = AdminAccount(email="support@example.com", name="Support", roleId=str(role.id))
    await staff.insert()
    owner_role = Role(name="Marketing", permissions=["admin.access", "marketing.write"])
    await owner_role.insert()
    owner = AdminAccount(email="mkt@example.com", name="Marketing", roleId=str(owner_role.id))
    await owner.insert()
    await _people()

    app = create_app(with_lifespan=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        denied = await client.get(
            "/api/admin/whatsapp/campaigns", headers={"Authorization": f"Bearer {create_access_token(staff.id)}"}
        )
        client.headers["Authorization"] = f"Bearer {create_access_token(owner.id)}"
        preview = await client.post("/api/admin/whatsapp/campaigns/audience-preview", json={"audience": {"segment": "all"}})
        created = await client.post(
            "/api/admin/whatsapp/campaigns",
            json={"name": "Drop", "templateName": "drop_launch", "params": [{"source": "firstName"}]},
        )
        cid = created.json()["_id"]
        sent = await client.post(f"/api/admin/whatsapp/campaigns/{cid}/send")
        again = await client.post(f"/api/admin/whatsapp/campaigns/{cid}/send")
        settings = await client.get("/api/admin/whatsapp/settings")

    assert denied.status_code == 403
    assert preview.json() == {"count": 2}
    assert sent.status_code == 200 and sent.json()["status"] == "sending"
    assert again.status_code == 400
    body = settings.json()
    assert body["configured"] is True and body["webhookUrl"].endswith("/api/whatsapp/webhook")
    assert body["phone"]["verifiedName"] == "Urban Aana"

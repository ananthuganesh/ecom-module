"""WhatsApp marketing campaigns: audience selection and the background sender.

Starting a campaign writes one queued ``WhatsAppMessage`` per recipient
(``dedupeKey`` = ``campaign:<id>:<phone>``), so restarts never double-send.
The loop drains queued rows in small batches; Meta rate-limit errors pause the
campaign and leave rows queued, other errors fail just that row.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any

from bson import ObjectId
from pymongo.errors import BulkWriteError

from app.documents import Order, User, WhatsAppCampaign, WhatsAppContact, WhatsAppMessage
from app.services import whatsapp as wa
from app.services.customers import customer_mongo_filter

SEGMENTS = ("all", "ordered", "never_ordered", "ordered_within_days", "inactive_days")
PARAM_SOURCES = ("firstName", "name", "static")
LOOP_SECONDS = 10
BATCH_SIZE = 25
CONCURRENCY = 5
MAX_ATTEMPTS = 3
PAUSE_SECONDS = 120
# Throughput / spam / account rate limits: pause and retry later.
RATE_LIMIT_CODES = {4, 80007, 130429, 131048}


def normalize_audience(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    segment = raw.get("segment") if raw.get("segment") in SEGMENTS else "all"
    out: dict[str, Any] = {"segment": segment}
    if segment in {"ordered_within_days", "inactive_days"}:
        try:
            out["days"] = max(1, min(int(raw.get("days") or 30), 3650))
        except (TypeError, ValueError):
            out["days"] = 30
    return out


def normalize_params(raw: Any) -> list[dict[str, str]]:
    out = []
    for row in raw if isinstance(raw, list) else []:
        if not isinstance(row, dict):
            continue
        source = row.get("source") if row.get("source") in PARAM_SOURCES else "static"
        out.append({"source": source, "value": str(row.get("value") or "")[:1024]})
    return out[:20]


async def _last_order_by_customer() -> dict[str, datetime]:
    rows = await Order.get_pymongo_collection().aggregate(
        [
            {"$match": {"status": {"$nin": ["abandoned", "cancelled"]}, "customerId": {"$ne": None}}},
            {"$group": {"_id": "$customerId", "last": {"$max": "$createdAt"}}},
        ]
    ).to_list(length=None)
    return {str(r["_id"]): r.get("last") for r in rows if r.get("_id") is not None}


async def audience_recipients(audience: dict | None) -> list[dict[str, Any]]:
    """Subscribed customers with a WhatsApp-able phone in the segment, one per phone.

    Accounts sharing a phone are judged together: any unsubscribed account
    excludes the number, and an order on any of them counts for the segment.
    """
    audience = normalize_audience(audience)
    query = {**customer_mongo_filter(), "phone": {"$nin": [None, ""]}}
    users = await User.get_pymongo_collection().find(
        query, {"name": 1, "firstName": 1, "phone": 1, "whatsappSubscribed": 1}
    ).to_list(length=None)

    segment = audience["segment"]
    last_order: dict[str, datetime] = {}
    if segment != "all":
        last_order = await _last_order_by_customer()
    cutoff = datetime.utcnow() - timedelta(days=audience.get("days", 30))

    opted_out = {
        c["phone"]
        for c in await WhatsAppContact.get_pymongo_collection().find({"optedOut": True}, {"phone": 1}).to_list(length=None)
    }

    by_phone: dict[str, dict[str, Any]] = {}
    unsubscribed: set[str] = set(opted_out)
    for user in users:
        phone = wa.normalize_phone(user.get("phone"))
        if not phone:
            continue
        if user.get("whatsappSubscribed") is False:
            unsubscribed.add(phone)
        entry = by_phone.setdefault(
            phone,
            {"phone": phone, "userId": user["_id"], "name": user.get("name") or user.get("firstName") or "", "last": None},
        )
        last = last_order.get(str(user["_id"]))
        if last and (entry["last"] is None or last > entry["last"]):
            entry["last"] = last

    out: list[dict[str, Any]] = []
    for phone, entry in by_phone.items():
        last = entry.pop("last")
        if phone in unsubscribed:
            continue
        if segment == "ordered" and not last:
            continue
        if segment == "never_ordered" and last:
            continue
        if segment == "ordered_within_days" and not (last and last >= cutoff):
            continue
        if segment == "inactive_days" and not (last and last < cutoff):
            continue
        out.append(entry)
    return out


async def start_campaign(campaign: WhatsAppCampaign) -> WhatsAppCampaign:
    """Queue one message per recipient and switch the campaign to sending."""
    recipients = await audience_recipients(campaign.audience)
    now = datetime.utcnow()
    rows = [
        {
            "direction": "out",
            "kind": "campaign",
            "phone": r["phone"],
            "recipientName": r["name"] or None,
            "userId": r["userId"],
            "campaignId": campaign.id,
            "dedupeKey": f"campaign:{campaign.id}:{r['phone']}",
            "templateName": campaign.templateName,
            "language": campaign.language,
            "status": "queued",
            "attempts": 0,
            "createdAt": now,
            "updatedAt": now,
        }
        for r in recipients
    ]
    coll = WhatsAppMessage.get_pymongo_collection()
    if rows:
        try:
            await coll.insert_many(rows, ordered=False)
        except BulkWriteError:
            pass  # Already-queued recipients from an earlier start.
    total = await coll.count_documents({"campaignId": campaign.id})
    # Targeted update: counters are $inc'd concurrently by sends and webhooks.
    await WhatsAppCampaign.get_pymongo_collection().update_one(
        {"_id": campaign.id, "status": {"$in": ["draft", "scheduled", "sending"]}},
        {
            "$set": {
                "counts.total": total,
                "status": "sending",
                "startedAt": campaign.startedAt or now,
                "updatedAt": now,
            }
        },
    )
    return await WhatsAppCampaign.get(campaign.id)


async def cancel_campaign(campaign: WhatsAppCampaign) -> WhatsAppCampaign:
    now = datetime.utcnow()
    await WhatsAppCampaign.get_pymongo_collection().update_one(
        {"_id": campaign.id},
        {"$set": {"status": "cancelled", "completedAt": now, "updatedAt": now}},
    )
    await WhatsAppMessage.get_pymongo_collection().update_many(
        {"campaignId": campaign.id, "status": "queued"},
        {"$set": {"status": "cancelled", "updatedAt": now}},
    )
    return await WhatsAppCampaign.get(campaign.id)


def _param_value(param: dict, row: WhatsAppMessage) -> str:
    source = param.get("source")
    if source == "firstName":
        return wa.first_name(row.recipientName)
    if source == "name":
        return (row.recipientName or "").strip() or "there"
    return str(param.get("value") or "")


async def _send_row(campaign: WhatsAppCampaign, template: dict | None, row: WhatsAppMessage) -> dict[str, Any]:
    components = wa.build_components(
        template,
        body_params=[_param_value(p, row) for p in campaign.params or []],
        header_media_url=campaign.headerMediaUrl,
        header_text=campaign.name,
        button_suffix=campaign.buttonParam,
    )
    try:
        return await wa.send_template(row.phone, campaign.templateName, campaign.language, components)
    except Exception as exc:
        return {"ok": False, "code": None, "error": str(exc)[:300]}


async def send_campaign_batch(campaign: WhatsAppCampaign) -> dict[str, Any]:
    """Send up to BATCH_SIZE queued rows. Returns {"sent", "failed", "paused", "more", "done"}."""
    out = {"sent": 0, "failed": 0, "paused": False, "more": False, "done": False}
    rows = (
        await WhatsAppMessage.find(
            WhatsAppMessage.campaignId == campaign.id, WhatsAppMessage.status == "queued"
        )
        .limit(BATCH_SIZE)
        .to_list()
    )
    campaigns = WhatsAppCampaign.get_pymongo_collection()
    if not rows:
        now = datetime.utcnow()
        await campaigns.update_one(
            {"_id": campaign.id, "status": "sending"},
            {"$set": {"status": "completed", "completedAt": now, "updatedAt": now}},
        )
        out["done"] = True
        return out

    template = await wa.ensure_template(campaign.templateName, campaign.language)
    sem = asyncio.Semaphore(CONCURRENCY)

    async def _one(row: WhatsAppMessage):
        async with sem:
            return row, await _send_row(campaign, template, row)

    coll = WhatsAppMessage.get_pymongo_collection()
    for row, result in await asyncio.gather(*(_one(r) for r in rows)):
        code = result.get("code")
        retryable = not result.get("ok") and (code in RATE_LIMIT_CODES or str(result.get("error", "")).startswith("network"))
        if retryable and row.attempts + 1 < MAX_ATTEMPTS:
            out["paused"] = True
            await coll.update_one({"_id": row.id}, {"$inc": {"attempts": 1}, "$set": {"updatedAt": datetime.utcnow()}})
            continue
        await wa.record_result(row, result)
        out["sent" if result.get("ok") else "failed"] += 1

    if out["paused"]:
        now = datetime.utcnow()
        await campaigns.update_one(
            {"_id": campaign.id},
            {"$set": {"pausedUntil": now + timedelta(seconds=PAUSE_SECONDS), "updatedAt": now}},
        )
    out["more"] = len(rows) == BATCH_SIZE and not out["paused"]
    return out


async def run_due_campaigns() -> dict[str, Any]:
    if not wa.is_configured():
        return {"skipped": True, "reason": "not_configured"}
    now = datetime.utcnow()
    for campaign in await WhatsAppCampaign.find(
        WhatsAppCampaign.status == "scheduled", WhatsAppCampaign.scheduledAt <= now
    ).to_list():
        await start_campaign(campaign)

    more = False
    sent = failed = 0
    for campaign in await WhatsAppCampaign.find(WhatsAppCampaign.status == "sending").to_list():
        if campaign.pausedUntil and campaign.pausedUntil > now:
            continue
        result = await send_campaign_batch(campaign)
        sent += result["sent"]
        failed += result["failed"]
        more = more or result["more"]
    return {"sent": sent, "failed": failed, "more": more}


async def whatsapp_campaign_loop(stop_event: asyncio.Event) -> None:
    """Background sender started from app lifespan."""
    while not stop_event.is_set():
        delay = LOOP_SECONDS
        try:
            result = await run_due_campaigns()
            if result.get("sent") or result.get("failed"):
                print(f"[WhatsApp] Campaign batch: {result}")
            if result.get("more"):
                delay = 1
        except Exception as exc:
            print(f"[WhatsApp] Campaign loop error: {exc}")
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=delay)
        except asyncio.TimeoutError:
            pass


async def campaign_failures(campaign_id: Any, limit: int = 10) -> list[dict[str, Any]]:
    cid = ObjectId(str(campaign_id)) if ObjectId.is_valid(str(campaign_id)) else campaign_id
    rows = await WhatsAppMessage.get_pymongo_collection().aggregate(
        [
            {"$match": {"campaignId": cid, "status": "failed"}},
            {"$group": {"_id": {"code": "$errorCode", "title": "$errorTitle"}, "count": {"$sum": 1}}},
            {"$sort": {"count": -1}},
            {"$limit": limit},
        ]
    ).to_list(length=None)
    return [{"code": r["_id"].get("code"), "title": r["_id"].get("title"), "count": r["count"]} for r in rows]

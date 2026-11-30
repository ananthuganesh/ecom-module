"""WhatsApp Cloud API: Meta webhook (public) and admin settings / campaigns / message log."""

from __future__ import annotations

import hmac
import json
import re
from datetime import datetime, timezone
from typing import Any

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from app.deps import MarketingReader, MarketingWriter
from app.documents import WhatsAppCampaign, WhatsAppContact, WhatsAppMessage
from app.serializers import doc_to_dict
from app.services import whatsapp as wa
from app.services import whatsapp_campaigns as campaigns_svc
from app.services import whatsapp_webhook
from app.services.pagination import page_payload, parse_pagination
from app.services.rate_limit import rate_limit_dependency

router = APIRouter(prefix="/api/whatsapp", tags=["whatsapp"])
admin_router = APIRouter(prefix="/api/admin/whatsapp", tags=["admin-whatsapp"])

_TEMPLATE_NAME = re.compile(r"^[a-z0-9_]{1,512}$")


# ---------------------------------------------------------------- webhook


@router.get("/webhook")
async def verify_webhook(
    mode: str = Query("", alias="hub.mode"),
    token: str = Query("", alias="hub.verify_token"),
    challenge: str = Query("", alias="hub.challenge"),
):
    """Meta's subscription handshake: echo hub.challenge when the verify token matches."""
    expected = wa.verify_token()
    if mode == "subscribe" and expected and hmac.compare_digest(token, expected):
        return PlainTextResponse(challenge)
    raise HTTPException(status_code=403, detail="Verification failed")


@router.post("/webhook")
async def receive_webhook(
    request: Request,
    # A campaign produces ~3 status callbacks per recipient; the signature is the real gate.
    _: None = Depends(rate_limit_dependency("wa-webhook", limit=3000)),
):
    secret = wa.app_secret()
    if not secret:
        raise HTTPException(status_code=503, detail="WhatsApp app secret is required")
    body = await request.body()
    if not whatsapp_webhook.verify_signature(body, request.headers.get("x-hub-signature-256"), secret):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")
    try:
        payload = json.loads(body.decode("utf-8") or "{}")
    except ValueError:
        return {"status": "ignored"}
    try:
        await whatsapp_webhook.process_payload(payload)
    except Exception as exc:  # Acknowledge anyway; Meta retries would only repeat the failure.
        print(f"[WhatsApp] webhook processing error: {exc}")
    return {"status": "ok"}


# ---------------------------------------------------------------- settings & templates


def _webhook_url() -> str:
    from app.services.email_templates import site_url

    return f"{site_url().rstrip('/')}/api/whatsapp/webhook"


@admin_router.get("/settings")
async def get_settings_view(_: MarketingReader):
    creds = wa.credentials()
    templates = await wa.cached_templates()
    return {
        "configured": wa.is_configured(),
        "credentials": {
            "accessToken": bool(creds["token"]),
            "phoneNumberId": creds["phoneNumberId"] or None,
            "wabaId": creds["wabaId"] or None,
            "appSecret": bool(wa.app_secret()),
            "verifyToken": bool(wa.verify_token()),
            "graphVersion": creds["version"],
        },
        "webhookUrl": _webhook_url(),
        "phone": await wa.phone_info() if wa.is_configured() else None,
        "prefs": await wa.get_prefs(),
        "templatesSyncedAt": templates["syncedAt"],
        "templateCount": len(templates["items"]),
    }


@admin_router.put("/settings")
async def save_settings(body: dict, _: MarketingWriter):
    return {"prefs": await wa.save_prefs(body or {})}


@admin_router.get("/templates")
async def list_templates(_: MarketingReader):
    return await wa.cached_templates()


@admin_router.post("/templates/sync")
async def sync_templates(_: MarketingWriter):
    result = await wa.sync_templates()
    if not result.get("ok"):
        raise HTTPException(status_code=502, detail=f"Template sync failed: {result.get('error')}")
    return result


class SendTestBody(BaseModel):
    phone: str = Field(min_length=6, max_length=32)
    templateName: str = Field(min_length=1, max_length=512)
    language: str = Field(default="en", max_length=10)
    params: list[str] = Field(default_factory=list, max_length=20)
    headerMediaUrl: str | None = Field(default=None, max_length=2000)
    buttonParam: str | None = Field(default=None, max_length=2000)


@admin_router.post("/test-send")
async def test_send(body: SendTestBody, _: MarketingWriter):
    if not wa.is_configured():
        raise HTTPException(status_code=400, detail="WhatsApp is not configured")
    if not wa.normalize_phone(body.phone):
        raise HTTPException(status_code=400, detail="Enter a valid phone number with country code")
    template = await wa.find_template(body.templateName, body.language)
    components = wa.build_components(
        template,
        body_params=body.params,
        header_media_url=body.headerMediaUrl or None,
        header_text=body.params[0] if body.params else None,
        button_suffix=body.buttonParam or None,
    )
    result = await wa.send_tracked(
        phone=body.phone,
        template=body.templateName,
        language=body.language or "en",
        components=components,
        kind="test",
    )
    if not result.get("ok"):
        raise HTTPException(status_code=502, detail=f"Send failed: {result.get('error') or result.get('reason')}")
    return result


# ---------------------------------------------------------------- campaigns


def _oid(value: str) -> ObjectId:
    if not ObjectId.is_valid(value):
        raise HTTPException(status_code=400, detail="Invalid id")
    return ObjectId(value)


async def _campaign(campaign_id: str) -> WhatsAppCampaign:
    campaign = await WhatsAppCampaign.get(_oid(campaign_id))
    if not campaign:
        raise HTTPException(status_code=404, detail="Campaign not found")
    return campaign


class CampaignBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    templateName: str = Field(min_length=1, max_length=512)
    language: str = Field(default="en", max_length=10)
    params: list[dict] = Field(default_factory=list)
    headerMediaUrl: str | None = Field(default=None, max_length=2000)
    buttonParam: str | None = Field(default=None, max_length=2000)
    audience: dict = Field(default_factory=lambda: {"segment": "all"})


def _apply_campaign_body(campaign: WhatsAppCampaign, body: CampaignBody) -> None:
    name = body.templateName.strip().lower()
    if not _TEMPLATE_NAME.match(name):
        raise HTTPException(status_code=400, detail="Template name may only use a-z, 0-9 and _")
    campaign.name = body.name.strip()
    campaign.templateName = name
    campaign.language = (body.language or "en").strip() or "en"
    campaign.params = campaigns_svc.normalize_params(body.params)
    campaign.headerMediaUrl = (body.headerMediaUrl or "").strip() or None
    campaign.buttonParam = (body.buttonParam or "").strip() or None
    campaign.audience = campaigns_svc.normalize_audience(body.audience)
    campaign.updatedAt = datetime.utcnow()


@admin_router.get("/campaigns")
async def list_campaigns(
    _: MarketingReader,
    page: int | None = Query(None, ge=1),
    limit: int | None = Query(None, ge=1, le=200),
):
    sk, lim, pg = parse_pagination(page=page, limit=limit)
    total = await WhatsAppCampaign.find_all().count()
    rows = await WhatsAppCampaign.find_all().sort([("createdAt", -1)]).skip(sk).limit(lim).to_list()
    return page_payload([doc_to_dict(r) for r in rows], total=total, page=pg, limit=lim)


@admin_router.post("/campaigns")
async def create_campaign(body: CampaignBody, admin: MarketingWriter):
    campaign = WhatsAppCampaign(name=body.name, templateName=body.templateName, createdBy=getattr(admin, "email", None))
    _apply_campaign_body(campaign, body)
    await campaign.insert()
    return doc_to_dict(campaign)


@admin_router.post("/campaigns/audience-preview")
async def audience_preview(body: dict, _: MarketingReader):
    recipients = await campaigns_svc.audience_recipients((body or {}).get("audience"))
    return {"count": len(recipients)}


@admin_router.get("/campaigns/{campaign_id}")
async def get_campaign(campaign_id: str, _: MarketingReader):
    campaign = await _campaign(campaign_id)
    data = doc_to_dict(campaign)
    data["failures"] = await campaigns_svc.campaign_failures(campaign.id)
    data["queued"] = await WhatsAppMessage.find(
        WhatsAppMessage.campaignId == campaign.id, WhatsAppMessage.status == "queued"
    ).count()
    return data


@admin_router.put("/campaigns/{campaign_id}")
async def update_campaign(campaign_id: str, body: CampaignBody, _: MarketingWriter):
    campaign = await _campaign(campaign_id)
    if campaign.status not in {"draft", "scheduled"}:
        raise HTTPException(status_code=400, detail="Only draft or scheduled campaigns can be edited")
    _apply_campaign_body(campaign, body)
    await campaign.save()
    return doc_to_dict(campaign)


@admin_router.delete("/campaigns/{campaign_id}")
async def delete_campaign(campaign_id: str, _: MarketingWriter):
    campaign = await _campaign(campaign_id)
    if campaign.status != "draft":
        raise HTTPException(status_code=400, detail="Only drafts can be deleted; cancel a sent campaign instead")
    await campaign.delete()
    return {"ok": True}


@admin_router.post("/campaigns/{campaign_id}/send")
async def send_campaign(campaign_id: str, _: MarketingWriter):
    campaign = await _campaign(campaign_id)
    if campaign.status not in {"draft", "scheduled"}:
        raise HTTPException(status_code=400, detail=f"Campaign is already {campaign.status}")
    if not wa.is_configured():
        raise HTTPException(status_code=400, detail="WhatsApp is not configured")
    campaign = await campaigns_svc.start_campaign(campaign)
    return doc_to_dict(campaign)


class ScheduleBody(BaseModel):
    scheduledAt: datetime


@admin_router.post("/campaigns/{campaign_id}/schedule")
async def schedule_campaign(campaign_id: str, body: ScheduleBody, _: MarketingWriter):
    campaign = await _campaign(campaign_id)
    if campaign.status not in {"draft", "scheduled"}:
        raise HTTPException(status_code=400, detail=f"Campaign is already {campaign.status}")
    when = body.scheduledAt
    if when.tzinfo is not None:  # store naive UTC like every other datetime here
        when = when.astimezone(timezone.utc).replace(tzinfo=None)
    if when <= datetime.utcnow():
        raise HTTPException(status_code=400, detail="Pick a time in the future")
    campaign.status = "scheduled"
    campaign.scheduledAt = when
    campaign.updatedAt = datetime.utcnow()
    await campaign.save()
    return doc_to_dict(campaign)


@admin_router.post("/campaigns/{campaign_id}/cancel")
async def cancel_campaign(campaign_id: str, _: MarketingWriter):
    campaign = await _campaign(campaign_id)
    if campaign.status in {"completed", "cancelled"}:
        raise HTTPException(status_code=400, detail=f"Campaign is already {campaign.status}")
    if campaign.status == "draft":
        raise HTTPException(status_code=400, detail="Drafts haven't been sent; delete it instead")
    return doc_to_dict(await campaigns_svc.cancel_campaign(campaign))


# ---------------------------------------------------------------- message log & contacts


@admin_router.get("/messages")
async def list_messages(
    _: MarketingReader,
    page: int | None = Query(None, ge=1),
    limit: int | None = Query(None, ge=1, le=200),
    kind: str | None = Query(None, max_length=20),
    direction: str | None = Query(None, pattern="^(in|out)$"),
    status: str | None = Query(None, max_length=20),
    phone: str | None = Query(None, max_length=32),
    campaignId: str | None = Query(None, max_length=32),
):
    sk, lim, pg = parse_pagination(page=page, limit=limit)
    query: dict[str, Any] = {}
    if kind:
        query["kind"] = kind
    if direction:
        query["direction"] = direction
    if status:
        query["status"] = status
    if phone:
        normalized = wa.normalize_phone(phone)
        query["phone"] = normalized or re.sub(r"\D", "", phone)
    if campaignId:
        query["campaignId"] = _oid(campaignId)
    total = await WhatsAppMessage.find(query).count()
    rows = await WhatsAppMessage.find(query).sort([("createdAt", -1)]).skip(sk).limit(lim).to_list()

    phones = list({r.phone for r in rows})
    opted = {
        c.phone
        for c in await WhatsAppContact.find({"phone": {"$in": phones}, "optedOut": True}).to_list()
    } if phones else set()
    items = []
    for r in rows:
        data = doc_to_dict(r)
        data.pop("dedupeKey", None)
        data["optedOut"] = r.phone in opted
        items.append(data)
    return page_payload(items, total=total, page=pg, limit=lim)


@admin_router.post("/contacts/{phone}/opt-out")
async def opt_out_contact(phone: str, _: MarketingWriter):
    contact = await wa.set_opt_out(phone, True, source="admin")
    if not contact:
        raise HTTPException(status_code=400, detail="Invalid phone number")
    return doc_to_dict(contact)


@admin_router.post("/contacts/{phone}/opt-in")
async def opt_in_contact(phone: str, _: MarketingWriter):
    contact = await wa.set_opt_out(phone, False, source="admin")
    if not contact:
        raise HTTPException(status_code=400, detail="Invalid phone number")
    return doc_to_dict(contact)

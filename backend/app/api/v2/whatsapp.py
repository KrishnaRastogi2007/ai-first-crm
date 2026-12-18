"""Manage CRM templates and prepare authorized WhatsApp click-to-chat links."""

import hmac
from hashlib import sha256

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from app.core.config import settings
from app.core.dependencies import require_roles
from app.db.database import get_db
from app.modules.communication.drafting import draft_languages
from app.modules.communication.repository import WhatsAppRepository
from app.modules.communication.schemas import BulkConfirm, BulkPrepare, Confirmation, DraftRequest, EditTemplate, OpenChat, OpenDraft, RecordId, Template
from app.modules.communication.service import WhatsAppService
from app.modules.communication.templates import TEMPLATE_FIELDS

router = APIRouter(prefix="/api/v2/whatsapp", tags=["WhatsApp"])
operator = require_roles("admin", "sales_manager", "field_representative")
admin = require_roles("admin")


def get_service(db=Depends(get_db)) -> WhatsAppService:
    return WhatsAppService(WhatsAppRepository(db))


@router.get("/config")
async def provider_config(user=Depends(operator), service: WhatsAppService = Depends(get_service)):
    return service.config()


@router.post("/bulk/prepare")
async def bulk_prepare(data: BulkPrepare, user=Depends(operator), service: WhatsAppService = Depends(get_service)):
    return await service.bulk_prepare(data, user)


@router.post("/bulk/confirm")
async def bulk_confirm(data: BulkConfirm, user=Depends(operator), service: WhatsAppService = Depends(get_service)):
    return await service.bulk_confirm(data, user)


@router.get("/webhook", response_class=PlainTextResponse)
async def verify_webhook(mode: str = Query(alias="hub.mode"), token: str = Query(alias="hub.verify_token"),
                         challenge: str = Query(alias="hub.challenge")):
    expected = settings.META_WEBHOOK_VERIFY_TOKEN.get_secret_value()
    if not expected or mode != "subscribe" or not hmac.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(403, "Webhook verification failed.")
    return challenge


@router.post("/webhook")
async def receive_webhook(request: Request, service: WhatsAppService = Depends(get_service)):
    secret = settings.META_APP_SECRET.get_secret_value()
    body = await request.body()
    expected = "sha256=" + hmac.new(secret.encode(), body, sha256).hexdigest()
    signature = request.headers.get("X-Hub-Signature-256", "")
    if not secret or not hmac.compare_digest(signature.encode(), expected.encode()):
        raise HTTPException(403, "Webhook signature verification failed.")
    try:
        payload = await request.json()
    except ValueError:
        raise HTTPException(400, "Invalid webhook payload.") from None
    if not isinstance(payload, dict):
        raise HTTPException(400, "Invalid webhook payload.")
    if payload.get("object") == "whatsapp_business_account":
        await service.webhook_statuses(payload)
    return {"received": True}


@router.get("/templates")
async def templates(
    user=Depends(operator), service: WhatsAppService = Depends(get_service)
):
    return await service.templates(user)


@router.post("/templates", status_code=201)
async def create(
    data: Template, user=Depends(admin), service: WhatsAppService = Depends(get_service)
):
    return await service.create(data, user)


@router.put("/templates/{key}")
async def update(
    key: RecordId,
    data: EditTemplate,
    user=Depends(admin),
    service: WhatsAppService = Depends(get_service),
):
    return await service.update(key, data, user)


@router.delete("/templates/{key}", status_code=204)
async def delete(key: RecordId, version: int = Query(gt=0), user=Depends(admin),
                 service: WhatsAppService = Depends(get_service)):
    await service.delete(key, version, user)


@router.get("/hcps/{hcp_id}/activities")
async def activities(
    hcp_id: RecordId,
    user=Depends(operator),
    service: WhatsAppService = Depends(get_service),
):
    return await service.activities(hcp_id, user)


@router.get("/hcps/{hcp_id}/preview")
async def preview(
    hcp_id: RecordId,
    template_id: RecordId,
    product_id: RecordId | None = None,
    product_version: RecordId | None = None,
    user=Depends(operator),
    service: WhatsAppService = Depends(get_service),
):
    return await service.preview(hcp_id, template_id, user, product_id, product_version)


@router.post("/hcps/{hcp_id}/open")
async def open_chat(
    hcp_id: RecordId,
    data: OpenChat,
    user=Depends(operator),
    service: WhatsAppService = Depends(get_service),
):
    return await service.open_chat(hcp_id, data, user)

@router.get("/brochures")
async def brochures(user=Depends(operator), service: WhatsAppService = Depends(get_service)):
    return await service.brochures()


@router.post("/hcps/{hcp_id}/activities/{activity_id}/confirm")
async def confirm(hcp_id: RecordId, activity_id: RecordId, data: Confirmation,
                  user=Depends(operator), service: WhatsAppService = Depends(get_service)):
    return await service.confirm(hcp_id, activity_id, data, user)


@router.get("/options")
async def options(user=Depends(operator)):
    return {
        "ai_draft_enabled": settings.WHATSAPP_AI_ENABLED,
        "draft_languages": draft_languages(),
        "default_language": settings.WHATSAPP_AI_LANGUAGE,
        "template_fields": TEMPLATE_FIELDS,
    }


@router.post("/hcps/{hcp_id}/draft")
async def create_draft(hcp_id: RecordId, data: DraftRequest | None = None, user=Depends(operator),
                       service: WhatsAppService = Depends(get_service)):
    return await service.draft(
        hcp_id, user, data.language if data else None,
        detailed_context=data.detailed_context if data else False,
        product_id=data.product_id if data else None,
        product_version=data.product_version if data else None,
        interaction_id=data.interaction_id if data else None,
    )


@router.get("/hcps/{hcp_id}/draft-sources")
async def draft_sources(hcp_id: RecordId, user=Depends(operator),
                        service: WhatsAppService = Depends(get_service)):
    return await service.draft_sources(hcp_id, user)


@router.post("/hcps/{hcp_id}/draft/open")
async def open_draft(hcp_id: RecordId, data: OpenDraft, user=Depends(operator),
                     service: WhatsAppService = Depends(get_service)):
    return await service.open_draft(hcp_id, data, user)

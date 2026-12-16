"""Receive Brevo transactional delivery events."""

from typing import Literal

from fastapi import APIRouter, Depends, Header, Query

from app.core.authorization import Permission
from app.core.dependencies import require_permission
from app.db.database import get_db
from app.modules.mail.repository import MailRepository
from app.modules.mail.schemas import DeliveryEvent, DeliveryStatus
from app.modules.mail.service import MailService

router = APIRouter()


def get_service(db=Depends(get_db)) -> MailService:
    return MailService(MailRepository(db))


@router.post("/mail/brevo", status_code=204)
async def brevo_event(
    event: DeliveryEvent,
    authorization: str = Header(""),
    service: MailService = Depends(get_service),
):
    return await service.brevo_event(event, authorization)


@router.get("/mail/deliveries")
async def list_deliveries(
    kind: Literal["reset", "reminder"] | None = None,
    status: DeliveryStatus | None = None,
    activity: Literal["error", "complaint"] | None = None,
    page: int = Query(1, ge=1, le=2147483647),
    user=Depends(require_permission(Permission.MAIL_READ)),
    service: MailService = Depends(get_service),
):
    return await service.list_deliveries(kind, status, activity, page, user)

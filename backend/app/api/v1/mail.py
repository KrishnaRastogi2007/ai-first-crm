"""Receive Brevo transactional delivery events."""
import hmac
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.core.config import settings
from app.db.database import get_db

router = APIRouter()
EVENTS = {
    "delivered": "delivered", "hard_bounce": "hard_bounce", "hardBounce": "hard_bounce",
    "blocked": "blocked", "invalid": "invalid", "invalid_email": "invalid",
    "soft_bounce": "soft_bounce", "softBounce": "soft_bounce", "deferred": "deferred",
}


ACTIVITY_EVENTS = {
    "sent": "sent",
    "request": "sent",
    "error": "error",
    "spam": "complaint",
    "complaint": "complaint",
}


class DeliveryEvent(BaseModel):
    event: str
    message_id: str = Field(alias="message-id", max_length=512)
    ts_event: int | None = Field(default=None, ge=0, le=253402300799)


@router.post("/mail/brevo", status_code=204)
async def brevo_event(event: DeliveryEvent, authorization: str = Header(""), db=Depends(get_db)):
    secret = settings.BREVO_WEBHOOK_SECRET.get_secret_value().strip()
    if not secret or not hmac.compare_digest(authorization.encode(), f"Bearer {secret}".encode()):
        raise HTTPException(401, "Invalid webhook credentials")
    status = EVENTS.get(event.event)
    message_id = event.message_id.strip().strip("<>")
    activity = ACTIVITY_EVENTS.get(event.event)
    if not message_id or not (status or activity):
        return
    if activity:
        timestamp = datetime.fromtimestamp(event.ts_event, timezone.utc) if event.ts_event is not None else None
        await db.execute(text("""
            INSERT INTO mail_delivery(message_id, status, sent_at, error_at, complaint_at)
            VALUES (:id, 'accepted', :sent, :error, :complaint)
            ON CONFLICT(message_id) DO UPDATE SET
                sent_at=least(mail_delivery.sent_at, excluded.sent_at),
                error_at=greatest(mail_delivery.error_at, excluded.error_at),
                complaint_at=least(mail_delivery.complaint_at, excluded.complaint_at)
        """), {
            "id": message_id,
            **{
                field: (timestamp or datetime.now(timezone.utc)) if activity == field else None
                for field in ("sent", "error", "complaint")
            },
        })
        await db.commit()
        return
    await db.execute(text("""
        INSERT INTO mail_delivery(message_id, status) VALUES (:id, :status)
        ON CONFLICT(message_id) DO UPDATE SET status=excluded.status, updated_at=now()
        WHERE mail_delivery.status IN ('accepted','soft_bounce','deferred')
          AND mail_delivery.status <> excluded.status
    """), {"id": message_id, "status": status})
    await db.commit()

"""Business rules for mail."""

import hmac
from datetime import datetime, timezone

from fastapi import HTTPException

from app.core.config import settings
from app.modules.mail.repository import MailRepository
from app.modules.mail.schemas import DeliveryEvent

EVENTS = {
    "delivered": "delivered",
    "hard_bounce": "hard_bounce",
    "hardBounce": "hard_bounce",
    "blocked": "blocked",
    "invalid": "invalid",
    "invalid_email": "invalid",
    "soft_bounce": "soft_bounce",
    "softBounce": "soft_bounce",
    "deferred": "deferred",
}

ACTIVITY_EVENTS = {
    "sent": "sent",
    "request": "sent",
    "error": "error",
    "spam": "complaint",
    "complaint": "complaint",
}


class MailService:
    def __init__(self, repository: MailRepository):
        self.repository = repository

    async def brevo_event(self, event: DeliveryEvent, authorization):
        secret = settings.BREVO_WEBHOOK_SECRET.get_secret_value().strip()
        if not secret or not hmac.compare_digest(
            authorization.encode(), f"Bearer {secret}".encode()
        ):
            raise HTTPException(401, "Invalid webhook credentials")
        status = EVENTS.get(event.event)
        message_id = event.message_id.strip().strip("<>")
        activity = ACTIVITY_EVENTS.get(event.event)
        if not message_id or not (status or activity):
            return
        if activity:
            timestamp = (
                datetime.fromtimestamp(event.ts_event, timezone.utc)
                if event.ts_event is not None
                else None
            )
            await self.repository.record_activity(
                {
                    "id": message_id,
                    **{
                        field: (timestamp or datetime.now(timezone.utc))
                        if activity == field
                        else None
                        for field in ("sent", "error", "complaint")
                    },
                }
            )
            await self.repository.commit()
            return
        await self.repository.record_status({"id": message_id, "status": status})
        await self.repository.commit()

    async def list_deliveries(self, kind, status, activity, page, user):
        """Return a limited, read-only view of mail receipts for administrators."""
        if user.role == "compliance_officer":
            if kind == "reset":
                raise HTTPException(403, "Password reset receipts require admin access")
            kind = "reminder"
        limit = 20
        rows = await self.repository.list_deliveries(
            {
                "kind": kind,
                "status": status,
                "activity": activity,
                "size": limit + 1,
                "offset": (page - 1) * limit,
            }
        )
        return {"items": rows[:limit], "has_more": len(rows) > limit}

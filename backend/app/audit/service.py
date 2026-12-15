from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditEvent
from app.audit.repository import fetch_events


async def list_events(db: AsyncSession, before: int | None, limit: int, **filters) -> list[AuditEvent]:
    rows = await fetch_events(db, before, limit, **filters)
    return [AuditEvent.model_validate(row) for row in rows]

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from app.audit.models import AuditEvent
from app.audit.service import list_events
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authorization import Permission
from app.core.dependencies import require_permission
from app.db.database import get_db

router = APIRouter()


@router.get("/audit", response_model=list[AuditEvent], dependencies=[Depends(require_permission(Permission.AUDIT_READ))])
async def list_audit_events(
    before: int | None = Query(None, gt=0),
    limit: int = Query(50, ge=1, le=100),
    actor: str | None = Query(None, max_length=100),
    role: Literal["admin", "sales_manager", "field_representative", "compliance_officer"] | None = None,
    action: Literal["INSERT", "UPDATE", "DELETE", "READ"] | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    db: AsyncSession = Depends(get_db),
):
    return await list_events(db, before, limit, actor=actor, role=role, action=action, from_date=from_date, to_date=to_date)

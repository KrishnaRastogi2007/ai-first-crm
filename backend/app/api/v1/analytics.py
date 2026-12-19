"""Read-only CRM analytics with role-scoped reporting."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query

from app.core.dependencies import require_roles
from app.db.database import get_db
from app.modules.analytics.repository import AnalyticsRepository
from app.modules.analytics.schemas import AnalyticsOptions, DashboardResponse
from app.modules.analytics.service import AnalyticsService

router = APIRouter()
analytics_user = require_roles("admin", "sales_manager", "field_representative", "compliance_officer")


def get_service(db=Depends(get_db)) -> AnalyticsService:
    return AnalyticsService(AnalyticsRepository(db))


@router.get("/analytics/dashboard", response_model=DashboardResponse, response_model_exclude_none=True)
async def dashboard(
    month: str | None = Query(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    from_date: date | None = None,
    to_date: date | None = None,
    representative_id: int | None = Query(None, gt=0, le=2147483647),
    product_id: int | None = Query(None, gt=0, le=2147483647),
    interaction_type: Literal["meeting", "call", "email", "visit", "video_call", "other"] | None = None,
    user=Depends(analytics_user),
    service: AnalyticsService = Depends(get_service),
):
    return await service.dashboard(user, month, from_date, to_date, representative_id, product_id, interaction_type)


@router.get("/analytics/options", response_model=AnalyticsOptions)
async def options(
    representative_query: str = Query("", max_length=100),
    product_query: str = Query("", max_length=150),
    user=Depends(analytics_user),
    service: AnalyticsService = Depends(get_service),
):
    return await service.options(user, representative_query, product_query)

"""Read-only CRM analytics for administrators and sales managers."""

from fastapi import APIRouter, Depends, Query

from app.core.dependencies import require_roles
from app.db.database import get_db
from app.modules.analytics.repository import AnalyticsRepository
from app.modules.analytics.schemas import DashboardResponse
from app.modules.analytics.service import AnalyticsService

router = APIRouter()


def get_service(db=Depends(get_db)) -> AnalyticsService:
    return AnalyticsService(AnalyticsRepository(db))


@router.get("/analytics/dashboard", response_model=DashboardResponse)
async def dashboard(
    month: str | None = Query(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    user=Depends(require_roles("admin", "sales_manager")),
    service: AnalyticsService = Depends(get_service),
):
    return await service.dashboard(month)

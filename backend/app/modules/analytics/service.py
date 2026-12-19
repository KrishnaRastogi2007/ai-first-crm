"""Reporting periods and dashboard response assembly."""

from calendar import monthrange
from datetime import datetime, timezone

from fastapi import HTTPException

from app.modules.analytics.repository import AnalyticsRepository
from app.modules.analytics.schemas import DashboardResponse


class AnalyticsService:
    def __init__(self, repository: AnalyticsRepository):
        self.repository = repository

    async def dashboard(self, month: str | None) -> DashboardResponse:
        now = datetime.now(timezone.utc)
        try:
            start = datetime.strptime(month or now.strftime("%Y-%m"), "%Y-%m").replace(tzinfo=timezone.utc)
        except ValueError:
            raise HTTPException(422, "Select a valid reporting month.") from None
        if start.year < 2000 or start > now:
            raise HTTPException(422, "Select a reporting month between 2000 and the current month.")

        end = (start.replace(year=start.year + 1, month=1) if start.month == 12
               else start.replace(month=start.month + 1))
        days = monthrange(start.year, start.month)[1]
        labels = [f"{first}–{min(first + 6, days)}" for first in range(1, days + 1, 7)]
        data = await self.repository.dashboard(start, min(end, now), now)
        for product in data["products"]:
            product["weeks"] = product["weeks"][:len(labels)]
        return DashboardResponse(
            month=start.strftime("%Y-%m"), period_start=start, period_end=end, as_of=now,
            week_labels=labels, **data,
        )

"""Reporting windows and authorization-aware metric definitions."""

from datetime import date, datetime, timedelta, timezone
from math import ceil

from fastapi import HTTPException

from app.modules.analytics.repository import AnalyticsRepository
from app.modules.analytics.schemas import AnalyticsOptions, DashboardResponse, PerformanceComparison

MANAGERS = {"admin", "sales_manager"}
MIN_DATE = date(2000, 1, 1)
MAX_RANGE_DAYS = 366


def month_start(value: datetime) -> datetime:
    return value.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def next_month(value: datetime) -> datetime:
    return (value + timedelta(days=32)).replace(day=1)


def percentage(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator * 100, 1) if denominator else None


class AnalyticsService:
    def __init__(self, repository: AnalyticsRepository):
        self.repository = repository

    async def options(self, user, representative_query: str, product_query: str) -> AnalyticsOptions:
        if "\x00" in representative_query or "\x00" in product_query:
            raise HTTPException(422, "Invalid search text.")
        return AnalyticsOptions(**await self.repository.options(
            user.role in MANAGERS, user.role in {"admin", "compliance_officer"},
            representative_query.strip(), product_query.strip(),
        ))

    async def dashboard(self, user, month: str | None, from_date: date | None = None,
                        to_date: date | None = None, representative_id: int | None = None,
                        product_id: int | None = None, interaction_type: str | None = None) -> DashboardResponse:
        now = datetime.now(timezone.utc)
        custom = from_date is not None or to_date is not None
        if custom:
            if month is not None or from_date is None or to_date is None:
                raise HTTPException(422, "Choose either a reporting month or both range dates.")
            if not MIN_DATE <= from_date <= to_date <= now.date():
                raise HTTPException(422, "Choose a valid reporting date range.")
            start = datetime.combine(from_date, datetime.min.time(), tzinfo=timezone.utc)
            end = datetime.combine(to_date + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
        else:
            try:
                start = datetime.strptime(month or now.strftime("%Y-%m"), "%Y-%m").replace(tzinfo=timezone.utc)
            except ValueError:
                raise HTTPException(422, "Select a valid reporting month.") from None
            if start.date() < MIN_DATE or start > now:
                raise HTTPException(422, "Select a reporting month between 2000 and the current month.")
            end = next_month(start)

        days = (end - start).days
        if days > MAX_RANGE_DAYS:
            raise HTTPException(422, "A custom report can cover up to 366 days.")
        can_rank = user.role in MANAGERS
        can_review = user.role != "field_representative"
        can_compare = user.role != "compliance_officer"
        if representative_id is not None:
            if not can_rank:
                raise HTTPException(403, "Only administrators and sales managers can filter representatives.")
            if not await self.repository.is_representative(representative_id):
                raise HTTPException(422, "Select an existing field representative.")
        scoped_rep = user.id if user.role == "field_representative" else representative_id
        data_end = min(end, now)
        previous_start = start - timedelta(days=days) if custom else month_start(start - timedelta(days=1))
        previous_end = min(start, previous_start + (data_end - start)) if custom or data_end < end else start
        pitch_step = max(7, ceil(days / 5))
        labels = []
        for offset in range(0, days, pitch_step):
            first = start + timedelta(days=offset)
            last = min(end - timedelta(days=1), first + timedelta(days=pitch_step - 1))
            labels.append(f"{first.strftime('%d %b')}–{last.strftime('%d %b')}" if custom else f"{first.day}–{last.day}")
        activity_granularity = "daily" if days <= 62 else "weekly" if days <= 120 else "monthly"
        activity_step = 1 if activity_granularity == "daily" else 7
        data = await self.repository.dashboard({
            "start": start, "end": data_end, "period_end": end, "as_of": now,
            "previous_start": previous_start, "previous_end": previous_end,
            "representative_id": scoped_rep, "product_id": product_id, "interaction_type": interaction_type,
            "personal_scope": user.role == "field_representative",
            "can_rank": can_rank, "can_review": can_review, "can_compare": can_compare,
            "pitch_step": pitch_step, "activity_step": activity_step,
            "activity_monthly": activity_granularity == "monthly",
        })
        for product in data["products"]:
            product["weeks"] = product["weeks"][:len(labels)]
        kpis = data["kpis"]
        kpis["coverage_percent"] = percentage(kpis["contacted_hcps"], kpis["assigned_hcps"])
        statuses = data["followup_statuses"]
        kpis["completion_rate"] = percentage(statuses["completed"], sum(statuses.values()) - statuses["cancelled"])
        comparison = None
        if can_compare:
            current, previous = data["current_performance"], data["previous_performance"]
            current_total = sum(current[key] for key in ("meetings", "calls", "visits"))
            previous_total = sum(previous[key] for key in ("meetings", "calls", "visits"))
            kpis["growth_percent"] = percentage(current_total - previous_total, previous_total)
            comparison = PerformanceComparison(previous_start=previous_start, previous_end=previous_end,
                                               current=current, previous=previous)
        points = {point["bucket_date"]: point for point in data["activity"]}
        activity = []
        bucket = month_start(start) if activity_granularity == "monthly" else start
        while bucket < data_end:
            point = points.get(bucket.date().isoformat(), {})
            activity.append({"date": bucket.date(),
                             **{key: point.get(key, 0) for key in ("meetings", "calls", "visits")}})
            bucket = next_month(bucket) if activity_granularity == "monthly" else bucket + timedelta(days=activity_step)
        return DashboardResponse(
            month=None if custom else start.strftime("%Y-%m"), period_start=start, period_end=end, as_of=now,
            week_labels=labels, activity_granularity=activity_granularity, kpis=kpis, products=data["products"],
            representatives=data["representatives"] if can_rank else None, sentiment=data["sentiment"],
            activity=activity, followup_statuses=statuses, compliance=data["compliance"] if can_review else None,
            comparison=comparison,
        )

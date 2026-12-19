from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field


class DashboardKPIs(BaseModel):
    assigned_hcps: int = Field(ge=0)
    visits: int = Field(ge=0)
    calls: int = Field(ge=0)
    open_followups: int = Field(ge=0)
    overdue_followups: int = Field(ge=0)
    flagged_reviews: int | None = Field(default=None, ge=0)
    meetings: int = Field(ge=0)
    completed_followups: int = Field(ge=0)
    contacted_hcps: int = Field(ge=0)
    coverage_percent: float | None
    completion_rate: float | None
    growth_percent: float | None = None


class ProductPitch(BaseModel):
    product_id: int
    name: str
    discussions: int = Field(ge=0)
    weeks: list[int] = Field(min_length=1, max_length=5)


class RepresentativePerformance(BaseModel):
    user_id: int
    name: str
    is_active: bool
    meetings: int = Field(ge=0)
    completed_followups: int = Field(ge=0)


class SentimentBreakdown(BaseModel):
    positive: int = Field(ge=0)
    mixed: int = Field(ge=0)
    negative: int = Field(ge=0)
    neutral: int = Field(ge=0)
    unrecorded: int = Field(ge=0)


class ActivityPoint(BaseModel):
    date: date
    meetings: int
    calls: int
    visits: int


class FollowupStatuses(BaseModel):
    pending: int
    in_progress: int
    overdue: int
    completed: int
    cancelled: int


class ComplianceOverview(BaseModel):
    pending_review: int
    verified: int
    flagged: int


class PerformanceTotals(BaseModel):
    meetings: int
    calls: int
    visits: int
    completed_followups: int


class PerformanceComparison(BaseModel):
    previous_start: datetime
    previous_end: datetime
    current: PerformanceTotals
    previous: PerformanceTotals


class AnalyticsOption(BaseModel):
    id: int
    name: str


class AnalyticsOptions(BaseModel):
    representatives: list[AnalyticsOption]
    products: list[AnalyticsOption]


class DashboardResponse(BaseModel):
    month: str | None = None
    period_start: datetime
    period_end: datetime
    as_of: datetime
    timezone: str = "UTC"
    week_labels: list[str]
    activity_granularity: Literal["daily", "weekly", "monthly"]
    kpis: DashboardKPIs
    products: list[ProductPitch]
    representatives: list[RepresentativePerformance] | None = None
    sentiment: SentimentBreakdown
    activity: list[ActivityPoint]
    followup_statuses: FollowupStatuses
    compliance: ComplianceOverview | None = None
    comparison: PerformanceComparison | None = None

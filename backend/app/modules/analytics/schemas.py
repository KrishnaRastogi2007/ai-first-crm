from datetime import datetime

from pydantic import BaseModel, Field


class DashboardKPIs(BaseModel):
    assigned_hcps: int = Field(ge=0)
    visits: int = Field(ge=0)
    calls: int = Field(ge=0)
    open_followups: int = Field(ge=0)
    overdue_followups: int = Field(ge=0)
    flagged_reviews: int = Field(ge=0)


class ProductPitch(BaseModel):
    product_id: int
    name: str
    discussions: int = Field(ge=0)
    weeks: list[int] = Field(min_length=4, max_length=5)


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


class DashboardResponse(BaseModel):
    month: str
    period_start: datetime
    period_end: datetime
    as_of: datetime
    timezone: str = "UTC"
    week_labels: list[str]
    kpis: DashboardKPIs
    products: list[ProductPitch]
    representatives: list[RepresentativePerformance]
    sentiment: SentimentBreakdown

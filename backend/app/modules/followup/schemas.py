from datetime import datetime

from typing import Literal
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


FollowUpStatus = Literal["pending", "in_progress", "completed", "cancelled"]


class FollowUpCreate(BaseModel):
    interaction_id: int = Field(gt=0)
    assigned_to: int = Field(gt=0)
    due_date: AwareDatetime
    status: FollowUpStatus = "pending"
    notes: str | None = Field(default=None, max_length=12000)


class FollowUpPatch(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"examples": [{"status": "completed"}]},
    )
    interaction_id: int | None = Field(default=None, gt=0)
    assigned_to: int | None = Field(default=None, gt=0)
    due_date: AwareDatetime | None = None
    status: FollowUpStatus | None = None
    notes: str | None = Field(default=None, max_length=12000)


class FollowUpResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    interaction_id: int
    assigned_to: int
    due_date: datetime
    status: str
    notes: str | None
    created_at: datetime
    updated_at: datetime

class PaginatedFollowupResponse(BaseModel):
    items:list[FollowUpResponse]
    page:int
    limit:int
    total:int
    pages:int
    


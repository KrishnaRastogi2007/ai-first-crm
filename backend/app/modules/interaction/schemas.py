from datetime import datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field, model_validator

InteractionType = Annotated[
    Literal["meeting", "call", "email", "visit", "video_call", "other"],
    BeforeValidator(lambda value: value.strip().lower() if isinstance(value, str) else value),
]


ShortText = Annotated[str, Field(min_length=1, max_length=200)]


class DistributedSample(BaseModel):
    name: ShortText
    quantity: int = Field(gt=0, le=10000)


class InteractionDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    attendees: list[ShortText] = Field(default_factory=list, max_length=100)
    materials: list[ShortText] = Field(default_factory=list, max_length=100)
    samples: list[DistributedSample] = Field(default_factory=list, max_length=100)
    sentiment: Literal["positive", "neutral", "negative"] | None = None
    topics: str = Field(default="", max_length=12000)
    outcomes: str = Field(default="", max_length=12000)
    transcript: str = Field(default="", max_length=64000)
    voice_consent: bool = False

    @model_validator(mode="after")
    def require_voice_consent(self):
        if self.transcript and not self.voice_consent:
            raise ValueError("Consent is required to store a voice transcript")
        return self


class PlannedAction(BaseModel):
    notes: str = Field(min_length=1, max_length=2000)
    due_date: AwareDatetime


class InteractionCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    hcp_id: int = Field(gt=0)
    interaction_type: InteractionType
    subject: str = Field(min_length=1, max_length=500)
    notes: str | None = Field(default=None, max_length=64000)
    interaction_date: AwareDatetime | None = None
    details: InteractionDetails | None = None
    followups: list[PlannedAction] = Field(default_factory=list, max_length=20)


class InteractionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    hcp_id: int
    user_id: int
    interaction_type: str
    subject: str
    notes: str | None
    meeting_summary: str | None = None
    details: InteractionDetails | None = None
    interaction_date: datetime
    created_at: datetime
    updated_at: datetime


class InteractionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    expected_updated_at: AwareDatetime
    subject: str | None = Field(default=None, min_length=1, max_length=500)
    interaction_type: InteractionType | None = None
    notes: str | None = Field(default=None, max_length=64000)
    interaction_date: AwareDatetime | None = None

class PaginatedInteractionResponse(BaseModel):
    items: list[InteractionResponse]
    page: int
    limit: int
    total: int
    pages: int

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from app.modules.interaction.location import LocationInput, VisitLocation

InteractionType = Annotated[
    Literal["meeting", "call", "email", "visit", "video_call", "other"],
    BeforeValidator(lambda value: value.strip().lower() if isinstance(value, str) else value),
]


ShortText = Annotated[str, Field(min_length=1, max_length=200)]


def clean_voice_text(value: str) -> str:
    if "\x00" in value:
        raise ValueError("Text must not contain null characters")
    return value


VoiceFactKind = Literal[
    "discussion", "product", "product_discussion", "product_feedback", "product_concern",
    "product_question", "product_interest", "objection", "positive_feedback", "open_question",
    "representative_commitment", "hcp_commitment", "outcome",
]


class VoiceFact(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: VoiceFactKind
    text: Annotated[str, Field(min_length=1, max_length=500), AfterValidator(clean_voice_text)]


class DistributedSample(BaseModel):
    name: ShortText
    quantity: int | None = Field(gt=0, le=10000)


Sentiment = Literal["positive", "neutral", "negative", "mixed"]


class InteractionDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    attendees: list[ShortText] = Field(default_factory=list, max_length=100)
    materials: list[ShortText] = Field(default_factory=list, max_length=100)
    samples: list[DistributedSample] = Field(default_factory=list, max_length=100)
    sentiment: Sentiment | None = None
    topics: str = Field(default="", max_length=12000)
    outcomes: str = Field(default="", max_length=12000)
    transcript: str = Field(default="", max_length=64000)
    voice_consent: bool = False
    voice_facts: list[VoiceFact] | None = Field(default=None, max_length=40)

    @model_validator(mode="after")
    def require_voice_consent(self):
        if self.transcript and not self.voice_consent:
            raise ValueError("Consent is required to store a voice transcript")
        return self


class PlannedAction(BaseModel):
    notes: str = Field(min_length=1, max_length=2000)
    due_date: AwareDatetime


ProductIDs = Annotated[list[Annotated[int, Field(strict=True, gt=0, le=2147483647)]], Field(max_length=20)]


class DiscussedProduct(BaseModel):
    id: int
    name: str


class InteractionCreate(LocationInput):
    model_config = ConfigDict(str_strip_whitespace=True)
    hcp_id: int = Field(gt=0)
    interaction_type: InteractionType
    subject: str = Field(min_length=1, max_length=500)
    notes: str | None = Field(default=None, max_length=64000)
    interaction_date: AwareDatetime | None = None
    details: InteractionDetails | None = None
    product_ids: ProductIDs = Field(default_factory=list)
    followups: list[PlannedAction] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def require_voice_workflow(self):
        if self.details and (self.details.transcript or self.details.voice_consent or self.details.voice_facts):
            raise ValueError("Use an approved voice draft to save voice data")
        if self.details and any(sample.quantity is None for sample in self.details.samples):
            raise ValueError("Provide a quantity for each manually entered sample")
        return self


class InteractionResponse(VisitLocation):
    model_config = ConfigDict(from_attributes=True)

    id: int
    hcp_id: int
    user_id: int
    interaction_type: str
    subject: str
    notes: str | None
    discussed_products: list[DiscussedProduct] | None = None
    meeting_summary: str | None = None
    details: InteractionDetails | None = None
    interaction_date: datetime
    created_at: datetime
    updated_at: datetime


class InteractionPatch(LocationInput):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    expected_updated_at: AwareDatetime
    product_ids: ProductIDs | None = None
    sentiment: Sentiment | None = None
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

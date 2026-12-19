from datetime import date as CalendarDate, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator,
)

from app.modules.followup.schemas import FollowUpStatus
from app.modules.interaction.location import LocationInput
from app.modules.interaction.schemas import Sentiment, InteractionType, VoiceFact, clean_voice_text

DraftStatus = Literal["consented", "processing", "draft", "approved", "rejected", "withdrawn", "failed", "expired"]
RecordId = Annotated[int, Field(strict=True, gt=0, le=2147483647)]
Text = Annotated[str, AfterValidator(clean_voice_text)]
Label = Annotated[Text, Field(min_length=1, max_length=200)]
CRM_VOICE_SCOPE = "record_transcribe_and_prepare_crm_draft_v1"
WHATSAPP_VOICE_SCOPE = "record_transcribe_crm_draft_and_whatsapp_followup_v1"


class VoicePayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ConsentRegistration(VoicePayload):
    hcp_id: RecordId
    interaction_id: RecordId | None = None
    request_id: UUID
    consent_confirmed: StrictBool
    whatsapp_followup_consent: StrictBool = False

    @field_validator("consent_confirmed")
    @classmethod
    def require_attestation(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Explicit doctor consent is required")
        return value


class Evidence(VoicePayload):
    quote: Text = Field(min_length=1, max_length=900)


class EvidencedLabel(Evidence):
    value: Label


class VoiceSample(VoicePayload):
    name: Label
    quantity: Annotated[int, Field(strict=True, gt=0, le=10000)] | None = None


class EvidencedSample(VoiceSample, Evidence):
    pass


class EvidencedSentiment(Evidence):
    value: Sentiment


class EvidencedMeetingDate(Evidence):
    date: CalendarDate | None = None
    local_time: str | None = Field(default=None, pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")


class FollowUpRecommendation(Evidence):
    notes: Label


class EvidencedFact(VoiceFact, Evidence):
    pass


class Commitment(Evidence):
    notes: Text = Field(min_length=1, max_length=900)
    responsible: Literal["representative", "hcp", "other"] | None = None
    date_as_spoken: Label | None = None
    explicit_date: CalendarDate | None = None
    status: FollowUpStatus | None = None
    possible_task_ids: list[RecordId] = Field(default_factory=list, max_length=5)


class Extraction(VoicePayload):
    hcp_context: Evidence | None = None
    subject: EvidencedLabel | None = None
    interaction_type: Evidence | None = None
    meeting_date: EvidencedMeetingDate | None = None
    summary: list[Evidence] = Field(default_factory=list, max_length=8)
    facts: list[EvidencedFact] = Field(default_factory=list, max_length=40)
    topics: list[Evidence] = Field(default_factory=list, max_length=15)
    attendees: list[EvidencedLabel] = Field(default_factory=list, max_length=30)
    samples: list[EvidencedSample] = Field(default_factory=list, max_length=30)
    materials: list[EvidencedLabel] = Field(default_factory=list, max_length=30)
    sentiment: EvidencedSentiment | None = None
    outcomes: list[Evidence] = Field(default_factory=list, max_length=12)
    commitments: list[Commitment] = Field(default_factory=list, max_length=20)
    followup_recommendations: list[FollowUpRecommendation] = Field(default_factory=list, max_length=5)
    recommendations: list[Label] = Field(default_factory=list, max_length=10)
    missing_information: list[Label] = Field(default_factory=list, max_length=10)


class VoiceDetailsPatch(VoicePayload):
    attendees: list[Label] | None = Field(default=None, max_length=100)
    materials: list[Label] | None = Field(default=None, max_length=100)
    samples: list[VoiceSample] | None = Field(default=None, max_length=100)
    sentiment: Sentiment | None = None
    topics: Text | None = Field(default=None, max_length=12000)
    outcomes: Text | None = Field(default=None, max_length=12000)
    voice_facts: list[VoiceFact] | None = Field(default=None, max_length=40)

    @model_validator(mode="after")
    def validate_clearing(self):
        if any(getattr(self, field) is None for field in self.model_fields_set - {"sentiment"}):
            raise ValueError("Use an empty list or text to clear structured details")
        return self


class VoiceInteractionPatch(VoicePayload):
    subject: Text | None = Field(default=None, min_length=1, max_length=500)
    interaction_type: InteractionType | None = None
    interaction_date: AwareDatetime | None = None
    notes: Text | None = Field(default=None, max_length=64000)
    meeting_summary: Text | None = Field(default=None, max_length=12000)
    details: VoiceDetailsPatch | None = None

    @model_validator(mode="after")
    def validate_clearing(self):
        for field in self.model_fields_set - {"notes", "meeting_summary"}:
            if getattr(self, field) is None:
                raise ValueError("Selected interaction fields require a value")
        return self


class ReviewedFollowUp(VoicePayload):
    id: RecordId | None = None
    notes: Text | None = Field(default=None, min_length=1, max_length=12000)
    due_date: AwareDatetime | None = None
    assigned_to: RecordId | None = None
    status: FollowUpStatus | None = None

    @model_validator(mode="after")
    def validate_fields(self):
        changes = self.model_fields_set - {"id"}
        if not changes or any(getattr(self, field) is None for field in changes):
            raise ValueError("Select task fields and supply their values")
        if self.id is None and not (self.notes and self.due_date and self.assigned_to):
            raise ValueError("New tasks require notes, a due date and a confirmed assignee")
        return self


class VoiceRevision(VoicePayload):
    revision: int = Field(strict=True, ge=1, le=2147483647)


class VoiceApprovalInput(VoiceRevision, LocationInput):
    pass


class VoiceReview(VoiceRevision):
    interaction: VoiceInteractionPatch
    followups: list[ReviewedFollowUp] = Field(default_factory=list, max_length=20)


class VoiceApproval(BaseModel):
    interaction_id: int
    followup_ids: list[int]


class VoiceDraftSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    hcp_id: int
    target_id: int | None
    owner_id: int
    purpose: str
    consent_scope: str
    status: DraftStatus
    consented_at: datetime
    withdrawn_at: datetime | None
    expires_at: datetime
    approved_at: datetime | None
    approved_by: int | None
    revision: int
    result: VoiceApproval | None


class VoiceDraftResponse(VoiceDraftSummary):
    transcript: str | None
    proposal: Extraction | None
    baseline: dict | None
    review: VoiceReview | None

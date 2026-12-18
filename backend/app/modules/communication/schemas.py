from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator, model_validator

from app.modules.communication.templates import validate_body

RecordId = Annotated[int, Field(gt=0, le=2147483647)]


class Template(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=120, pattern=r"^[^\x00]+$")
    body: str = Field(min_length=1, max_length=1500)
    active: bool = True
    check_body = field_validator("body")(validate_body)


class EditTemplate(Template):
    version: int = Field(gt=0)


class BrochureSelection(BaseModel):
    product_id: RecordId | None = None
    product_version: RecordId | None = None


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sent: bool
    create_followup: bool = False


class OpenChat(BrochureSelection):
    model_config = ConfigDict(extra="forbid")
    template_id: RecordId
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    request_id: UUID




class DraftRequest(BrochureSelection):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    language: str | None = Field(default=None, min_length=1, max_length=50)
    detailed_context: StrictBool = False
    interaction_id: RecordId | None = None


class OpenDraft(BrochureSelection):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=1500, pattern=r"^[^\x00]+$")
    recipient_token: str = Field(pattern=r"^[a-f0-9]{64}$")
    request_id: UUID


class BulkPrepare(BrochureSelection):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    hcp_ids: list[RecordId] = Field(min_length=1, max_length=50)
    template_id: RecordId | None = None
    ai_base_draft: str | None = Field(default=None, min_length=1, max_length=1500)
    language: str | None = Field(default=None, min_length=1, max_length=50)
    batch_id: UUID | None = None
    preview_only: StrictBool = False
    preview_token: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    check_body = field_validator("ai_base_draft")(lambda value: validate_body(value) if value is not None else None)

    @model_validator(mode="after")
    def validate_selection(self):
        if (self.template_id is None) == (self.ai_base_draft is None):
            raise ValueError("Select exactly one template or base draft.")
        if len(set(self.hcp_ids)) != len(self.hcp_ids):
            raise ValueError("HCP IDs must be unique.")
        if self.product_version is not None and self.product_id is None:
            raise ValueError("Select a product for its brochure version.")
        return self


class BulkConfirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    batch_id: UUID
    activity_ids: list[RecordId] = Field(min_length=1, max_length=50)
    create_followup: StrictBool = False

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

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

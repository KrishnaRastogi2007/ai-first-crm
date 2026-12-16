from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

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


class OpenChat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template_id: RecordId
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    request_id: UUID



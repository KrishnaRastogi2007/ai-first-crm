from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

MAX_PHOTO_BYTES = 3 * 1024 * 1024


class ProductInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=150)
    pricing: str = Field(default="", max_length=150)
    specifications: str = Field(default="", max_length=6000)
    brochure_url: HttpUrl | None = None
    photo: str | None = Field(None, max_length=MAX_PHOTO_BYTES * 4 // 3)

    @field_validator("name", "pricing", "specifications", check_fields=False)
    @classmethod
    def valid_text(cls, value):
        if chr(0) in value:
            raise ValueError("Invalid text")
        return value

    @field_validator("brochure_url")
    @classmethod
    def secure_link(cls, value):
        if value and (
            value.scheme != "https"
            or value.username
            or value.password
            or len(str(value)) > 2048
        ):
            raise ValueError("Use an HTTPS brochure link")
        return value


class ProductEdit(ProductInput):
    version: int = Field(gt=0, strict=True)
    remove_photo: bool = False


class ProductDecision(BaseModel):
    version: int = Field(gt=0, strict=True)
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    status: Literal["approved", "rejected"]
    remark: str = Field(default="", max_length=4000)

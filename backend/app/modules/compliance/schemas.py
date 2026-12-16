from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ReviewStatus = Literal["pending_review", "verified", "flagged"]


class Review(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    status: ReviewStatus
    remark: str = Field(default="", max_length=4000)

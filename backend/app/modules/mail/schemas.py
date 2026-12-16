from typing import Literal

from pydantic import BaseModel, Field


class DeliveryEvent(BaseModel):
    event: str
    message_id: str = Field(alias="message-id", max_length=512)
    ts_event: int | None = Field(default=None, ge=0, le=253402300799)


DeliveryStatus = Literal[
    "accepted",
    "delivered",
    "deferred",
    "soft_bounce",
    "hard_bounce",
    "blocked",
    "invalid",
]

"""Shared GPS policy for manual entries, voice approvals and edits."""

from datetime import UTC, datetime

from fastapi import HTTPException
from pydantic import AwareDatetime, BaseModel, Field, model_validator

from app.core.config import settings
from app.modules.interaction.models import Interaction


class VisitLocation(BaseModel):
    visit_latitude: float | None = Field(None, ge=-90, le=90, allow_inf_nan=False)
    visit_longitude: float | None = Field(None, ge=-180, le=180, allow_inf_nan=False)
    visit_location_accuracy_m: float | None = Field(None, ge=0, allow_inf_nan=False)
    location_captured_at: AwareDatetime | None = None


LOCATION_FIELDS = frozenset(VisitLocation.model_fields)


class LocationInput(VisitLocation):
    @model_validator(mode="before")
    @classmethod
    def ignore_disabled_location(cls, data):
        if not settings.ENABLE_GPS_CHECKIN and isinstance(data, dict):
            return {k: v for k, v in data.items() if k not in LOCATION_FIELDS}
        return data


def visit_location(
    kind: str,
    data: VisitLocation,
    existing: Interaction | None = None,
    *,
    changed_hcp: bool = False,
) -> dict:
    """Keep old visits editable. Never transfer a capture to another HCP."""
    was_visit = existing is not None and existing.interaction_type == "visit"
    clear = dict.fromkeys(LOCATION_FIELDS) if was_visit else {}
    if kind != "visit":
        return clear
    if not settings.ENABLE_GPS_CHECKIN:
        return clear if changed_hcp else {}
    supplied = data.model_fields_set & LOCATION_FIELDS
    if was_visit and not changed_hcp and not supplied:
        return {}
    if data.visit_latitude is None or data.visit_longitude is None:
        partial = any(getattr(data, key) is not None for key in supplied)
        if settings.GPS_CHECKIN_REQUIRED_FOR_VISIT or partial:
            raise HTTPException(
                422, "Capture GPS latitude and longitude before saving this visit."
            )
        return clear
    return {
        "visit_latitude": data.visit_latitude,
        "visit_longitude": data.visit_longitude,
        "visit_location_accuracy_m": data.visit_location_accuracy_m,
        "location_captured_at": data.location_captured_at or datetime.now(UTC),
    }

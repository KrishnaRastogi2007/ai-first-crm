import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.middleware.auth import get_current_user
from app.api.middleware.rate_limit import shared_limit
from app.core.config import settings
from app.core.dependencies import get_interaction_service

router = APIRouter(prefix="/interactions/{interaction_id}/map")


class Clinic(BaseModel):
    address: str = Field(min_length=3, max_length=300)


async def location(request, user, service, interaction_id, enabled):
    if not enabled:
        raise HTTPException(404, "Visit map tool disabled")
    if user.role not in {"admin", "compliance_officer", "sales_manager"}:
        raise HTTPException(403, "Internal visit review only")
    record = await service.get_interaction_by_id(interaction_id)
    if not record or record.visit_latitude is None or record.visit_longitude is None:
        raise HTTPException(404, "Visit location unavailable")
    key = settings.VISIT_GOOGLE_API_KEY.get_secret_value()
    if not key:
        raise HTTPException(503, "Configure the visit mapping service first")
    await shared_limit(request, "visit-map", 15, principal=str(user.id))
    return record, key


async def provider(method, url, **kwargs):
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            response = await client.request(method, url, **kwargs)
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(503, "Mapping provider unavailable") from None


@router.get("/address")
async def address(interaction_id: int, request: Request,
                  user=Depends(get_current_user), service=Depends(get_interaction_service)):
    row, key = await location(request, user, service, interaction_id,
                              settings.ENABLE_VISIT_ADDRESS)
    point = f"{row.visit_latitude},{row.visit_longitude}"
    data = await provider("GET", f"https://geocode.googleapis.com/v4/geocode/location/{point}",
                          headers={"X-Goog-Api-Key": key,
                                   "X-Goog-FieldMask": "results.formattedAddress"})
    results = data.get("results") or []
    if not results or not results[0].get("formattedAddress"):
        raise HTTPException(404, "No address found at this point")
    return {"address": results[0]["formattedAddress"]}


@router.post("/distance")
async def distance(interaction_id: int, clinic: Clinic, request: Request,
                   user=Depends(get_current_user), service=Depends(get_interaction_service)):
    row, key = await location(request, user, service, interaction_id,
                              settings.ENABLE_VISIT_ROAD_DISTANCE)
    data = await provider("POST", "https://routes.googleapis.com/directions/v2:computeRoutes",
                          headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": "routes.distanceMeters"},
                          json={"origin": {"location": {"latLng": {
                              "latitude": row.visit_latitude, "longitude": row.visit_longitude}}},
                                "destination": {"address": clinic.address}, "travelMode": "DRIVE"})
    routes = data.get("routes") or []
    if not routes:
        raise HTTPException(404, "No driving route found")
    return {"distance_m": routes[0].get("distanceMeters", 0)}

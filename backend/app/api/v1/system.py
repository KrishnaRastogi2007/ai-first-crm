from fastapi import APIRouter, Depends, Response

from app.api.middleware.auth import get_current_user
from app.core.config import settings

router = APIRouter(prefix="/system", dependencies=[Depends(get_current_user)])


@router.get("/features")
async def features(response: Response) -> dict[str, bool]:
    response.headers["Cache-Control"] = "no-store"
    return {
        "visit_map": settings.ENABLE_VISIT_MAP,
        "visit_address": settings.ENABLE_VISIT_ADDRESS,
        "visit_road_distance": settings.ENABLE_VISIT_ROAD_DISTANCE,
        "visit_route_planner": settings.ENABLE_VISIT_ROUTE_PLANNER,
        "visit_team_map": settings.ENABLE_VISIT_TEAM_MAP,
        "enable_gps_checkin": settings.ENABLE_GPS_CHECKIN,
        "gps_checkin_required_for_visit": settings.GPS_CHECKIN_REQUIRED_FOR_VISIT,
    }

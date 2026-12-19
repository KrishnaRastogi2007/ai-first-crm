from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.api.middleware.auth import get_current_user
from app.core.config import settings
from app.core.dependencies import get_interaction_service
from app.main import app
from app.modules.interaction.location import LOCATION_FIELDS
from app.modules.interaction.service import InteractionService
from app.tools.crm_request import _without_location

VISIT = {"hcp_id": 1, "subject": "Clinic", "interaction_type": "Visit"}
GPS = {"visit_latitude": 0, "visit_longitude": 77.5, "visit_location_accuracy_m": 15}


@pytest.fixture
def client(monkeypatch):
    repo = AsyncMock()

    async def save(row):
        row.id = 1
        row.created_at = row.updated_at = row.interaction_date = "2026-01-01T12:00:00Z"
        return row

    repo.create.side_effect = save
    service = InteractionService(repo, AsyncMock())
    user = SimpleNamespace(id=1, role="field_representative")
    overrides = app.dependency_overrides
    monkeypatch.setitem(overrides, get_current_user, lambda: user)
    monkeypatch.setitem(overrides, get_interaction_service, lambda: service)
    return TestClient(app, base_url="http://testserver/api/v1/")


def test_agent_results_exclude_visit_location():
    record = VISIT | GPS | {"location_captured_at": "2026-12-19T12:00:00Z"}
    assert _without_location(record) == VISIT
    assert _without_location({"items": [record]}) == {"items": [VISIT]}


def test_feature_flags_require_login():
    assert TestClient(app).get("/api/v1/system/features").status_code == 401


@pytest.mark.parametrize(
    "enabled,required", [(False, False), (False, True), (True, True), (True, False)]
)
def test_visit_policy(client, monkeypatch, enabled, required):
    monkeypatch.setattr(settings, "ENABLE_GPS_CHECKIN", enabled)
    monkeypatch.setattr(settings, "GPS_CHECKIN_REQUIRED_FOR_VISIT", required)
    flags = client.get("system/features")
    assert flags.json() == {
        "visit_map": False,
        "visit_address": False,
        "visit_road_distance": False,
        "visit_route_planner": False,
        "visit_team_map": False,

        "enable_gps_checkin": enabled,
        "gps_checkin_required_for_visit": required,
    }
    assert flags.headers["cache-control"] == "no-store"
    plain = client.post("interactions", json=VISIT)
    if enabled and required:
        assert plain.status_code == 422
        assert "GPS" in plain.json()["error"]["message"]
    else:
        assert plain.status_code == 200
        assert all(plain.json()[key] is None for key in LOCATION_FIELDS)

    response = client.post("interactions", json=VISIT | GPS)
    assert response.status_code == 200
    result = response.json()
    if enabled:
        assert GPS.items() <= result.items()
        assert result["location_captured_at"].endswith("Z")
    else:
        assert all(result[key] is None for key in LOCATION_FIELDS)

    call = client.post("interactions", json=VISIT | GPS | {"interaction_type": "call"})
    assert call.status_code == 200
    assert all(call.json()[key] is None for key in LOCATION_FIELDS)


@pytest.mark.parametrize("invalid", [
    {"visit_latitude": None}, {"visit_longitude": None}, {"visit_latitude": 91},
    {"visit_longitude": -181}, {"visit_location_accuracy_m": -1},
    {"location_captured_at": "2026-01-01T10:30:00"},
])
def test_invalid_gps(client, monkeypatch, invalid):
    monkeypatch.setattr(settings, "ENABLE_GPS_CHECKIN", True)
    monkeypatch.setattr(settings, "GPS_CHECKIN_REQUIRED_FOR_VISIT", False)
    assert client.post("interactions", json=VISIT | GPS | invalid).status_code == 422

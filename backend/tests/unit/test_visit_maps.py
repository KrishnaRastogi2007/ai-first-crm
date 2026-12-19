from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.middleware.auth import get_current_user
from app.api.v1 import visit_maps
from app.core.config import settings
from app.core.dependencies import get_interaction_service
from app.main import app


@pytest.mark.parametrize("action", ["address", "distance"])
def test_visit_provider_gates_and_result(action, monkeypatch):
    user = SimpleNamespace(role="sales_manager", id=1)
    service = AsyncMock()
    service.get_interaction_by_id.return_value = SimpleNamespace(
        visit_latitude=0, visit_longitude=77.5,
    )
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: user)
    monkeypatch.setitem(app.dependency_overrides, get_interaction_service, lambda: service)
    flag = "ENABLE_VISIT_ADDRESS" if action == "address" else "ENABLE_VISIT_ROAD_DISTANCE"
    provider = AsyncMock(return_value={"results": [{"formattedAddress": "Clinic"}],
                                       "routes": [{"distanceMeters": 150}]})
    monkeypatch.setattr(visit_maps, "provider", provider)
    monkeypatch.setattr(visit_maps, "shared_limit", AsyncMock())
    client = TestClient(app)
    url = "/api/v1/interactions/1/map/" + action

    def request():
        if action == "distance":
            return client.post(url, json={"address": "Clinic Street"})
        return client.get(url)

    monkeypatch.setattr(settings, flag, False)
    assert request().status_code == 404
    monkeypatch.setattr(settings, flag, True)
    user.role = "field_representative"
    assert request().status_code == 403
    user.role = "sales_manager"
    monkeypatch.setattr(settings, "VISIT_GOOGLE_API_KEY", SecretStr(""))
    assert request().status_code == 503
    provider.assert_not_awaited()
    monkeypatch.setattr(settings, "VISIT_GOOGLE_API_KEY", SecretStr("test"))
    expected = {"address": "Clinic"} if action == "address" else {"distance_m": 150}
    assert request().json() == expected

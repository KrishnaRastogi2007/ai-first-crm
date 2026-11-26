from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.v1 import followups, hcps, interactions
from app.core.dependencies import get_current_user
from app.db.base import Base
from app.db.database import get_db
from app.modules.auth.models import Users
from app.modules.followup.models import FollowUp
from app.modules.hcp.models import HCP
from app.modules.interaction.models import Interaction
from app.audit.router import router as audit_router


@pytest.mark.parametrize("role", ["compliance_officer", "sales_manager", "field_representative"])
async def test_audit_feed_denies_non_admin_roles(role):
    app = FastAPI()
    app.include_router(audit_router)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1, role=role)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/audit")).status_code == 403


@pytest.mark.asyncio
async def test_representative_record_access():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    due_date = datetime.now(timezone.utc)
    try:
        with Session(engine) as db:
            for user_id in (1, 2):
                db.add_all([
                    Users(id=user_id, name=f"Rep {user_id}", email=f"rep{user_id}@example.com",
                          password_hash="unused"),
                    HCP(id=user_id, name="Shared search term", specialty="Cardiology",
                        assigned_to=user_id),
                    Interaction(id=user_id, hcp_id=user_id, user_id=user_id,
                                interaction_type="call", subject="Call"),
                    FollowUp(id=user_id, interaction_id=user_id, assigned_to=user_id,
                             due_date=due_date),
                ])
            db.commit()
            async_db = SimpleNamespace(
                execute=AsyncMock(side_effect=db.execute),
                scalar=AsyncMock(side_effect=db.scalar),
                commit=AsyncMock(side_effect=db.commit),
                refresh=AsyncMock(side_effect=db.refresh),
            )
            app = FastAPI()
            for module in (hcps, interactions, followups):
                app.include_router(module.router)

            async def current_user(request: Request):
                return SimpleNamespace(
                    id=int(request.headers["X-Test-User"]), role="field_representative"
                )

            app.dependency_overrides[get_current_user] = current_user
            app.dependency_overrides[get_db] = lambda: async_db
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as client:
                for user_id, other_id in ((1, 2), (2, 1)):
                    headers = {"X-Test-User": str(user_id)}
                    for resource in ("hcps", "interactions", "followups"):
                        response = await client.get(
                            f"/{resource}", headers=headers,
                            params={"keyword": "shared"} if resource == "hcps" else {},
                        )
                        assert response.status_code == 200
                        assert response.json()["total"] == 1
                        assert [item["id"] for item in response.json()["items"]] == [user_id]
                        response = await client.get(f"/{resource}/{other_id}", headers=headers)
                        assert response.status_code == 404

                    data = {
                        "assigned_to": user_id,
                        "interaction_id": user_id,
                        "due_date": due_date.isoformat(),
                        "status": "completed",
                    }
                    response = await client.put(
                        f"/followups/{other_id}", headers=headers, json=data
                    )
                    assert response.status_code == 404
                    response = await client.put(
                        f"/followups/{user_id}", headers=headers,
                        json={**data, "assigned_to": other_id},
                    )
                    assert response.status_code == 403
                    response = await client.put(
                        f"/followups/{user_id}", headers=headers, json=data
                    )
                    assert response.status_code == 200
                    assert response.json()["status"] == "completed"

                db.get(HCP, 1).assigned_to = 2
                db.commit()
                old_rep = {"X-Test-User": "1"}
                assert (await client.get("/hcps/1", headers=old_rep)).status_code == 404
                assert (await client.get("/interactions/1", headers=old_rep)).status_code == 200
                assert (await client.delete("/hcps/1", headers={"X-Test-User": "2"})).status_code == 409
    finally:
        engine.dispose()

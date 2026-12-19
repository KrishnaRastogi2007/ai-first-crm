"""Verify reporting definitions and role protection against isolated PostgreSQL."""

import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.security import hash_password
from app.db.database import get_db
from app.main import app
from app.modules.auth.models import Users
from app.modules.followup.models import FollowUp
from app.modules.hcp.models import HCP
from app.modules.interaction.models import Interaction


def historical(day: int) -> datetime:
    return datetime(2001, 2, day, 12, tzinfo=timezone.utc)


@pytest.mark.asyncio
@pytest.mark.skipif(not os.getenv("CRM_TEST_DATABASE_URL"), reason="requires isolated PostgreSQL")
async def test_analytics_dashboard(monkeypatch):
    engine = create_async_engine(os.environ["CRM_TEST_DATABASE_URL"])
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    password = "Crm-test-password1!"

    async def test_db():
        async with sessions() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, test_db)
    user_ids, hcp_ids, interaction_ids, followup_ids = [], [], [], []
    try:
        async with sessions.begin() as db:
            password_hash = await hash_password(password)
            admin, manager, rep, officer = [Users(name=f"Analytics {name}", email=f"{uuid4()}@example.org",
                role=role, password_hash=password_hash) for name, role in
                (("Owner", "admin"), ("Manager", "sales_manager"), ("Operator", "field_representative"), ("Reviewer", "compliance_officer"))]
            db.add_all([admin, manager, rep, officer])
            await db.flush()
            user_ids = [admin.id, manager.id, rep.id, officer.id]

        path = "/api/v1/analytics/dashboard?month=2001-02"
        async with AsyncClient(transport=ASGITransport(app=app, client=("192.0.2.42", 12345)), base_url="http://test") as client:
            async def login(user):
                response = await client.post("/api/v1/auth/login", data={"username": user.email, "password": password})
                assert response.status_code == 200, response.text
                return {"Authorization": "Bearer " + response.json()["access_token"]}

            admin_headers, manager_headers, rep_headers, officer_headers = [await login(user) for user in (admin, manager, rep, officer)]
            assert (await client.get(path)).status_code == 401
            assert (await client.get(path, headers=rep_headers)).status_code == 403
            assert (await client.get(path, headers=officer_headers)).status_code == 403
            assert (await client.get("/api/v1/analytics/dashboard?month=2001-13", headers=admin_headers)).status_code == 422
            empty = await client.get(path, headers=admin_headers)
            assert empty.status_code == 200, empty.text
            baseline = empty.json()
            assert baseline["products"] == [] and baseline["representatives"] == []
            assert sum(baseline["sentiment"].values()) == 0

            now = datetime.now(timezone.utc)
            async with sessions.begin() as db:
                hcp = HCP(name="Analytics HCP", assigned_to=rep.id)
                unassigned = HCP(name="Analytics unassigned")
                db.add_all([hcp, unassigned])
                await db.flush()
                hcp_ids = [hcp.id, unassigned.id]
                meeting = Interaction(hcp_id=hcp.id, user_id=rep.id, interaction_type="meeting", subject="January product discussion",
                    interaction_date=historical(2), details={"sentiment":"positive"},
                    discussed_products=[{"id": 41, "name":"Original product"}, {"id":41,"name":"Original product"}])
                call = Interaction(hcp_id=hcp.id, user_id=rep.id, interaction_type="call", subject="Product call",
                    interaction_date=historical(10), details={"sentiment":"mixed"}, discussed_products=[{"id":41,"name":"Updated product"}])
                visit = Interaction(hcp_id=hcp.id, user_id=rep.id, interaction_type="visit", subject="Product visit",
                    interaction_date=historical(20), details={"sentiment":"negative"}, discussed_products=[{"id":42,"name":"Second product"}])
                no_feedback = Interaction(hcp_id=hcp.id, user_id=rep.id, interaction_type="email", subject="No feedback", interaction_date=historical(22))
                whatsapp = Interaction(hcp_id=hcp.id, user_id=rep.id, interaction_type="other", subject="WhatsApp Message Sent",
                    interaction_date=historical(23), request_key=f"whatsapp:{uuid4()}")
                outside = Interaction(hcp_id=hcp.id, user_id=rep.id, interaction_type="meeting", subject="Outside month", interaction_date=historical(1)-timedelta(days=1))
                db.add_all([meeting, call, visit, no_feedback, whatsapp, outside])
                await db.flush()
                interaction_ids = [record.id for record in (meeting, call, visit, no_feedback, whatsapp, outside)]
                open_task = FollowUp(interaction_id=meeting.id, assigned_to=rep.id, due_date=now-timedelta(days=1), status="pending")
                future_task = FollowUp(interaction_id=meeting.id, assigned_to=rep.id, due_date=now+timedelta(days=1), status="in_progress")
                completed = FollowUp(interaction_id=meeting.id, assigned_to=rep.id, due_date=now-timedelta(days=2), status="completed")
                db.add_all([open_task, future_task, completed])
                await db.flush()
                followup_ids = [open_task.id, future_task.id, completed.id]
                await db.execute(text("INSERT INTO interaction_reviews (interaction_id,status,remark,reviewer_id) VALUES (:id,'flagged','Test',:officer)"), {"id": meeting.id, "officer": officer.id})
                # Use the real audit event format, including repeated completion of a
                # task and a later edit; last-updated timestamps must not affect analytics.
                for day in (5, 6):
                    await db.execute(text("""INSERT INTO audit_events(actor_id,resource,record_id,action,changes,source,created_at)
                        VALUES (:actor,'followups',:id,'UPDATE',CAST(:changes AS jsonb),'api',:created)"""),
                        {"actor":rep.id,"id":completed.id,"changes":'{"status":{"old":"pending","new":"completed"}}',"created":historical(day)})

            response = await client.get(path, headers=manager_headers)
            assert response.status_code == 200, response.text
            data = response.json()
            assert data["timezone"] == "UTC" and len(data["week_labels"]) == 4
            assert data["kpis"] == {"assigned_hcps":baseline["kpis"]["assigned_hcps"]+1,"visits":1,"calls":1,
                "open_followups":baseline["kpis"]["open_followups"]+2,"overdue_followups":baseline["kpis"]["overdue_followups"]+1,
                "flagged_reviews":baseline["kpis"]["flagged_reviews"]+1}
            assert data["products"] == [
                {"product_id":41,"name":"Updated product","discussions":2,"weeks":[1,1,0,0]},
                {"product_id":42,"name":"Second product","discussions":1,"weeks":[0,0,1,0]},
            ]
            assert data["representatives"] == [{"user_id":rep.id,"name":rep.name,"is_active":True,"meetings":1,"completed_followups":1}]
            assert data["sentiment"] == {"positive":1,"mixed":1,"negative":1,"neutral":0,"unrecorded":1}
    finally:
        # The integration suite shares a disposable PostgreSQL database. Remove
        # this test's committed fixtures so other tests see their own records.
        async with sessions.begin() as db:
            await db.execute(text("DELETE FROM hcps WHERE id=ANY(CAST(:ids AS integer[]))"), {"ids":hcp_ids})
            await db.execute(text("DELETE FROM users WHERE id=ANY(CAST(:ids AS integer[]))"), {"ids":user_ids})
            await db.execute(text("""DELETE FROM audit_events WHERE actor_id=ANY(CAST(:users AS integer[]))
                OR (resource='hcps' AND record_id=ANY(CAST(:hcps AS integer[])))
                OR (resource IN ('interactions','interaction_reviews') AND record_id=ANY(CAST(:interactions AS integer[])))
                OR (resource='followups' AND record_id=ANY(CAST(:followups AS integer[])))"""),
                {"users":user_ids,"hcps":hcp_ids,"interactions":interaction_ids,"followups":followup_ids})
        await engine.dispose()

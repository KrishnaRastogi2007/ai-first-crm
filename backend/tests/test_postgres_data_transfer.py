"""Exercise real import/export APIs against the disposable PostgreSQL test database."""

import asyncio
import csv
import io
import os
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from openpyxl import Workbook, load_workbook
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.security import hash_password
from app.db.database import get_db
from app.main import app
from app.modules.auth.models import Users
from app.modules.followup.models import FollowUp
from app.modules.hcp.models import HCP
from app.modules.interaction.models import Interaction


def read_csv(response):
    assert response.status_code == 200, response.text
    return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))


@pytest.mark.asyncio
@pytest.mark.skipif(
    not os.getenv("CRM_TEST_DATABASE_URL"), reason="requires isolated PostgreSQL"
)
async def test_data_transfer(monkeypatch):
    engine = create_async_engine(os.environ["CRM_TEST_DATABASE_URL"])
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    password = "Crm-test-password1!"
    prefix = uuid4().hex[:10]
    gmail = f"{prefix}@gmail.com"
    phone = "+918765403219"
    ids = []

    async def test_db():
        async with sessions() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, test_db)
    try:
        async with sessions.begin() as db:
            password_hash = await hash_password(password)
            users = [
                Users(
                    name=f"Transfer {role}",
                    email=f"{prefix}-{role}@example.org",
                    role=role,
                    password_hash=password_hash,
                )
                for role in (
                    "admin",
                    "sales_manager",
                    "field_representative",
                    "compliance_officer",
                )
            ]
            db.add_all(users)
            await db.flush()
            ids = [user.id for user in users]
            db.add(
                HCP(
                    name="Legacy phone",
                    email=f"{prefix}legacy@gmail.com",
                    phone="08765403219",
                )
            )
        async with AsyncClient(
            transport=ASGITransport(app=app, client=("192.0.2.97", 12345)),
            base_url="http://test",
        ) as client:
            headers = []
            for user in users:
                login = await client.post(
                    "/api/v1/auth/login",
                    data={"username": user.email, "password": password},
                )
                assert login.status_code == 200, login.text
                headers.append(
                    {"Authorization": "Bearer " + login.json()["access_token"]}
                )
            admin, manager, rep, officer = headers
            csv_upload = (
                "name,email,phone,specializations\n"
                f"Doctor One,{gmail},+919876543219,Cardiology;Neurology\n"
                f"Doctor Two,{gmail.upper()},,\n"
                f"Doctor Three,{prefix}other@gmail.com,{phone},\n"
                "Doctor Four,wrong-email,,\n"
            ).encode()
            files = {"file": ("doctors.csv", csv_upload, "text/csv")}
            path = f"/api/v1/hcps/import?assigned_to={ids[2]}"
            assert (
                await client.post(path, files=files, headers=rep)
            ).status_code == 403
            assert (
                await client.post(path, files=files, headers=officer)
            ).status_code == 403
            preview = await client.post(path, files=files, headers=manager)
            assert preview.status_code == 200, preview.text
            assert (
                preview.json()["valid"],
                preview.json()["skipped"],
                preview.json()["invalid"],
                preview.json()["imported"],
            ) == (1, 2, 1, 0)
            async with sessions() as db:
                assert await db.scalar(select(HCP.id).where(HCP.email == gmail)) is None
            actual = await client.post(
                path + "&preview=false", files=files, headers=admin
            )
            assert actual.status_code == 200, actual.text
            assert actual.json()["imported"] == 1
            repeated = await client.post(
                path + "&preview=false", files=files, headers=manager
            )
            assert repeated.status_code == 200, repeated.text
            assert repeated.json()["imported"] == 0 and repeated.json()["skipped"] == 3
            workbook = Workbook()
            sheet = workbook.active
            sheet.append(["name", "email", "phone"])
            sheet.append(["Excel Doctor", f"{prefix}excel@gmail.com", ""])
            sheet.append(["Formula Doctor", f"{prefix}formula@gmail.com", "=1+1"])
            output = io.BytesIO()
            workbook.save(output)
            excel = await client.post(
                path + "&preview=false",
                headers=manager,
                files={"file": ("doctors.xlsx", output.getvalue())},
            )
            assert excel.status_code == 200, excel.text
            assert excel.json()["imported"] == 1 and excel.json()["invalid"] == 1
            async with sessions.begin() as db:
                hcp = await db.scalar(select(HCP).where(HCP.email == gmail))
                assert hcp.assigned_to == ids[2]
                assert {spec.name for spec in hcp.specializations} == {
                    "Cardiology",
                    "Neurology",
                }
                audit = await db.scalar(
                    text(
                        "SELECT count(*) FROM audit_events WHERE resource='hcps' "
                        "AND record_id=:id AND action='INSERT' AND actor_id=:actor "
                        "AND source='bulk_import'"
                    ),
                    {"id": hcp.id, "actor": ids[0]},
                )
                assert audit == 1
                interaction = Interaction(
                    hcp_id=hcp.id,
                    user_id=ids[2],
                    subject="=1+1",
                    interaction_type="meeting",
                    interaction_date=datetime(2003, 3, 31, 23, 59, tzinfo=timezone.utc),
                    discussed_products=[{"id": 9, "name": "Test product"}],
                    details={
                        "samples": [
                            {"name": "Test sample", "quantity": 3},
                            {"name": "Unknown count", "quantity": None},
                        ],
                        "sentiment": "positive",
                        "transcript": "Private transcript",
                    },
                )
                db.add(interaction)
                await db.flush()
                db.add(
                    FollowUp(
                        interaction_id=interaction.id,
                        assigned_to=ids[2],
                        due_date=datetime(2003, 3, 5, tzinfo=timezone.utc),
                        status="pending",
                    )
                )
            export = "/api/v1/reports/export?from_date=2003-03-01&to_date=2003-03-31"
            assert (
                await client.get(
                    export + "&report=interactions&format=csv", headers=rep
                )
            ).status_code == 403
            assert (
                await client.get(
                    export + "&report=interactions&format=csv", headers=officer
                )
            ).status_code == 403
            interactions = await client.get(
                export + "&report=interactions&format=csv", headers=manager
            )
            rows = read_csv(interactions)
            assert (
                len(rows) == 1
                and rows[0]["Subject"] == "'=1+1"
                and rows[0]["Sentiment"] == "positive"
            )
            assert "Private transcript" not in interactions.text
            samples = read_csv(
                await client.get(export + "&report=samples&format=csv", headers=admin)
            )
            assert [row["Quantity"] for row in samples] == ["3", ""]
            followups = read_csv(
                await client.get(
                    export + "&report=followups&format=csv", headers=manager
                )
            )
            assert len(followups) == 1 and followups[0]["Status"] == "pending"
            xlsx = await client.get(
                export + "&report=interactions&format=xlsx", headers=admin
            )
            assert xlsx.status_code == 200, xlsx.text
            exported = load_workbook(io.BytesIO(xlsx.content), read_only=True)
            assert exported.active["H2"].data_type == "s"
            assert exported.active["H2"].value == "'=1+1"
            exported.close()
            combined = read_csv(
                await client.get(
                    export + "&report=combined&format=csv", headers=manager
                )
            )
            assert [row["Report type"] for row in combined] == [
                "Interactions",
                "Sample distribution",
                "Sample distribution",
                "Follow-ups",
            ]
            combined_xlsx = await client.get(
                export + "&report=combined&format=xlsx", headers=admin
            )
            assert combined_xlsx.status_code == 200
            workbook = load_workbook(io.BytesIO(combined_xlsx.content), read_only=True)
            assert workbook.sheetnames == [
                "Interactions",
                "Sample distribution",
                "Follow-ups",
            ]
            assert len(list(workbook["Sample distribution"].values)) == 3
            workbook.close()
            for report in ("combined", "interactions", "samples", "followups"):
                pdf = await client.get(
                    export + f"&report={report}&format=pdf", headers=manager
                )
                assert pdf.status_code == 200, pdf.text
                assert pdf.headers["content-type"] == "application/pdf"
                assert pdf.content.startswith(b"%PDF-")
                assert pdf.content.rstrip().endswith(b"%%EOF")
            assert (
                await client.get(export + "&report=combined&format=pdf", headers=rep)
            ).status_code == 403
            # Simulate the requested maximum-sized onboarding and concurrent retries.
            batch = "name,email\n" + "".join(
                f"Bulk Doctor,{prefix}batch{number}@gmail.com\n"
                for number in range(2000)
            )
            bulk_files = {"file": ("batch.csv", batch.encode(), "text/csv")}
            concurrent = await asyncio.gather(
                *[
                    client.post(
                        path + "&preview=false", headers=actor, files=bulk_files
                    )
                    for actor in (admin, manager)
                ]
            )
            assert all(item.status_code == 200 for item in concurrent), [
                item.text for item in concurrent
            ]
            assert sorted(item.json()["imported"] for item in concurrent) == [0, 2000]
            too_many = await client.post(
                path,
                headers=admin,
                files={
                    "file": (
                        "too_many.csv",
                        (batch + f"Extra Doctor,{prefix}extra@gmail.com\n").encode(),
                    )
                },
            )
            assert too_many.status_code == 422
    finally:
        async with sessions.begin() as db:
            await db.execute(delete(HCP).where(HCP.email.like(prefix + "%")))
            if ids:
                await db.execute(delete(Users).where(Users.id.in_(ids)))
        await engine.dispose()

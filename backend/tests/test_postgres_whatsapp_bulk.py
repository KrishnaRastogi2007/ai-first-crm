"""Integration coverage for both bulk WhatsApp transports."""
import hashlib
import hmac
import json
import os
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.security import hash_password
from app.db.database import get_db
from app.main import app
from app.modules.auth.models import Users
from app.modules.communication.models import WhatsAppTemplate
from app.modules.communication.providers import MetaCloudProvider
from app.modules.hcp.models import HCP


@pytest.mark.asyncio
@pytest.mark.skipif(not os.getenv("CRM_TEST_DATABASE_URL"), reason="requires isolated PostgreSQL")
async def test_whatsapp_bulk_dual_mode(monkeypatch):
    engine = create_async_engine(os.environ["CRM_TEST_DATABASE_URL"])
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    password = "Crm-test-password1!"

    async def test_db():
        async with sessions() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, test_db)
    monkeypatch.setattr(settings, "WHATSAPP_PROVIDER", "wa_link")
    monkeypatch.setattr(settings, "WHATSAPP_BULK_ENABLED", True)
    try:
        async with sessions.begin() as db:
            password_hash = await hash_password(password)
            rep, manager, officer = [Users(name=role, role=role, email=f"{uuid4()}@example.org", password_hash=password_hash)
                                     for role in ("field_representative", "sales_manager", "compliance_officer")]
            db.add_all([rep, manager, officer])
            await db.flush()
            own = HCP(name="Bulk Own", phone="+919876543210", assigned_to=rep.id)
            invalid = HCP(name="Bulk Invalid", phone=None, assigned_to=rep.id)
            other = HCP(name="Bulk Other", phone="+919876543211", assigned_to=manager.id)
            template = WhatsAppTemplate(name="Bulk test", body="Hello {{hcp_name}} from {{rep_name}}")
            db.add_all([own, invalid, other, template])
        base = "/api/v2/whatsapp"
        async with AsyncClient(transport=ASGITransport(app=app, client=("192.0.2.41", 12345)), base_url="http://test") as client:
            async def login(user):
                result = await client.post("/api/v1/auth/login", data={"username": user.email, "password": password})
                assert result.status_code == 200, result.text
                return {"Authorization": "Bearer " + result.json()["access_token"]}

            rep_headers, manager_headers, officer_headers = [await login(user) for user in (rep, manager, officer)]
            data = {"hcp_ids": [own.id, invalid.id], "template_id": template.id, "batch_id": str(uuid4()), "language": "English"}
            assert (await client.get(base + "/config", headers=rep_headers)).json()["mode"] == "wa_link"
            assert (await client.post(base + "/bulk/prepare", json=data, headers=officer_headers)).status_code == 403
            forbidden = {**data, "hcp_ids": [own.id, other.id]}
            assert (await client.post(base + "/bulk/prepare", json=forbidden, headers=rep_headers)).status_code == 403
            preview = await client.post(base + "/bulk/prepare", json={**data, "preview_only": True}, headers=rep_headers)
            assert preview.status_code == 200, preview.text
            assert preview.json()["items"][0]["message"] == f"Hello {own.name} from {rep.name}"
            assert preview.json()["skipped_hcps"][0]["hcp_id"] == invalid.id
            payload = {**data, "preview_token": preview.json()["preview_token"]}
            prepared = await client.post(base + "/bulk/prepare", json=payload, headers=rep_headers)
            assert prepared.status_code == 200, prepared.text
            item = prepared.json()["items"][0]
            assert item["url"].startswith("https://wa.me/919876543210?")
            again = await client.post(base + "/bulk/prepare", json=payload, headers=rep_headers)
            assert again.json()["items"][0]["activity_id"] == item["activity_id"]
            confirmation = {"batch_id": data["batch_id"], "activity_ids": [item["activity_id"]], "create_followup": True}
            monkeypatch.setattr(settings, "WHATSAPP_BULK_ENABLED", False)
            assert not (await client.get(base + "/config", headers=rep_headers)).json()["bulk_enabled"]
            assert (await client.post(base + "/bulk/prepare", json=data, headers=rep_headers)).status_code == 403
            assert (await client.post(base + "/bulk/confirm", json=confirmation, headers=rep_headers)).status_code == 403
            assert (await client.get(base + "/templates", headers=rep_headers)).status_code == 200
            monkeypatch.setattr(settings, "WHATSAPP_BULK_ENABLED", True)
            assert (await client.post(base + "/bulk/confirm", json=confirmation, headers=manager_headers)).status_code == 403
            for _ in range(2):
                assert (await client.post(base + "/bulk/confirm", json=confirmation, headers=rep_headers)).status_code == 200
            async with sessions() as db:
                assert await db.scalar(text("SELECT count(*) FROM interactions i JOIN followups f ON i.id=f.interaction_id WHERE i.request_key=:key AND f.assigned_to=:actor"),
                                       {"key": f"whatsapp:{item['activity_id']}", "actor": rep.id}) == 1

            monkeypatch.setattr(settings, "WHATSAPP_PROVIDER", "meta_cloud")
            monkeypatch.setattr(settings, "META_WHATSAPP_TOKEN", SecretStr(""))
            meta_data = {"hcp_ids": [own.id, other.id], "ai_base_draft": "Hello {{hcp_name}}", "batch_id": str(uuid4())}
            assert (await client.post(base + "/bulk/prepare", json=meta_data, headers=manager_headers)).status_code == 503
            monkeypatch.setattr(settings, "META_WHATSAPP_TOKEN", SecretStr("test-token"))
            monkeypatch.setattr(settings, "META_PHONE_NUMBER_ID", "12345")
            monkeypatch.setattr(settings, "META_WEBHOOK_VERIFY_TOKEN", SecretStr("test-verify"))
            monkeypatch.setattr(settings, "META_APP_SECRET", SecretStr("test-signature"))
            calls = []

            async def fake_send(self, phone, message, reference):
                calls.append((phone, message, reference))
                return {"event": "submitted", "external_message_id": f"wamid.{reference}"}

            monkeypatch.setattr(MetaCloudProvider, "send", fake_send)
            result = await client.post(base + "/bulk/prepare", json=meta_data, headers=manager_headers)
            assert result.status_code == 200, result.text
            assert len(calls) == 2
            retry = await client.post(base + "/bulk/prepare", json=meta_data, headers=manager_headers)
            assert retry.status_code == 200 and len(calls) == 2
            assert (await client.get(base + "/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "test-verify", "hub.challenge": "123"})).text == "123"
            for event in ("read", "sent"):
                body = json.dumps({"object": "whatsapp_business_account", "entry": [{"changes": [{"value": {
                    "metadata": {"phone_number_id": "12345"}, "statuses": [{"id": f"wamid.{calls[0][2]}", "status": event}]}}]}]}).encode()
                signature = "sha256=" + hmac.new(b"test-signature", body, hashlib.sha256).hexdigest()
                assert (await client.post(base + "/webhook", content=body)).status_code == 403
                assert (await client.post(base + "/webhook", content=body, headers={"X-Hub-Signature-256": signature})).status_code == 200
            async with sessions() as db:
                assert await db.scalar(text("SELECT event FROM communication_activities WHERE external_message_id=:key"), {"key": f"wamid.{calls[0][2]}"}) == "read"
    finally:
        await engine.dispose()

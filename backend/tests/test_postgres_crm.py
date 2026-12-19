import asyncio
import os
from datetime import datetime, timedelta, timezone
from functools import partial
from uuid import uuid4
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.security import hash_password
from app.db.database import get_db
from app.main import app
from app.modules.auth.models import Users
from app.modules.hcp.models import HCP
from app.modules.hcp.repository import HCPRepository
from app.agents.hcp_agent.tool_registry import get_hcp_tools


@pytest.mark.asyncio
@pytest.mark.skipif(not os.getenv("CRM_TEST_DATABASE_URL"), reason="requires isolated PostgreSQL")
async def test_hcp_search_matches_wildcards_as_literal_characters():
    engine = create_async_engine(os.environ["CRM_TEST_DATABASE_URL"])
    try:
        async with async_sessionmaker(engine)() as db:
            actual = HCP(name="Dr Mira_01", specialty="Heart%Care",
                         email="mira_test@example.org", organization="Ridge_Clinic")
            similar = HCP(name="Dr MiraA01", specialty="Heart and Care",
                          email="mirabtest@example.org", organization="RidgeAClinic")
            db.add_all([actual, similar])
            await db.flush()
            repository = HCPRepository(db)
            for filters in (
                {"keyword": "%"},
                {"name": "mira_"},
                {"specialty": "HEART%"},
                {"email": "mira_"},
                {"email": " MIRA_TEST@EXAMPLE.ORG ", "email_exact": True},
                {"organization": "ridge_"},
                {"organization": "RIDGE_CLINIC", "organization_exact": True},
            ):
                rows, total = await repository.search_hcps(limit=20, offset=0, **filters)
                assert ([row.id for row in rows], total) == ([actual.id], 1), filters
    finally:
        await engine.dispose()


@pytest.mark.asyncio
@pytest.mark.skipif(not os.getenv("CRM_TEST_DATABASE_URL"), reason="requires isolated PostgreSQL")
async def test_crm_write_and_audit(monkeypatch):
    engine = create_async_engine(os.environ["CRM_TEST_DATABASE_URL"])
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    email = f"{uuid4()}@example.org"
    password = "Crm-test-password1!"

    async def test_db():
        async with sessions() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, test_db)
    try:
        async with sessions.begin() as db:
            admin = Users(name="Admin", email=email, password_hash=await hash_password(password),
                          role="admin", is_protected_admin=True)
            rep = Users(name="Rep_Sales", email=f"{uuid4()}@example.org", password_hash=admin.password_hash,
                        role="field_representative", phone="+91 (98765) 43210")
            manager = Users(name="RepASales", email=f"{uuid4()}@example.org", password_hash=admin.password_hash,
                            role="sales_manager")
            compliance = Users(name="Compliance", email=f"{uuid4()}@example.org", password_hash=admin.password_hash,
                               role="compliance_officer")
            db.add_all([admin, rep, manager, compliance])
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test/api/v1/") as client:
            ready = await client.get("http://test/ready")
            assert ready.status_code == 200
            assert ready.json()["database_name"] == engine.url.database
            login = await client.post("auth/login", data={"username": email.upper(), "password": password})
            assert login.status_code == 200
            tokens = login.json()
            client.headers["Authorization"] = f"Bearer {tokens['access_token']}"
            from app.modules.chat.repository import expire_chats
            async with sessions.begin() as db:
                await db.execute(text("""
                    INSERT INTO chat_turns(user_id, conversation_id, question, reply, created_at)
                    VALUES (:uid, 'a', 'recent', 'ok', now()),
                           (:uid, 'b', 'expired', 'old', now()-interval '25 hours'),
                           (:other, 'a', 'private', 'hidden', now())
                """), {"uid": admin.id, "other": rep.id})
            history = await client.get("chat/history")
            assert [item["question"] for item in history.json()["items"]] == ["recent"]
            async with sessions.begin() as db:
                await expire_chats(db)
                assert await db.scalar(text("SELECT count(*) FROM chat_turns WHERE user_id=:uid"),
                                       {"uid": admin.id}) == 1
            assert (await client.get("users")).status_code == 200
            for filters in (
                {"name": "REP_"},
                {"email": rep.email[:20].upper()},
                {"phone": "98765-43210"},
                {"user_id": rep.id},
                {"name": "rep", "role": "field_representative", "is_active": "true"},
            ):
                found = await client.get("users", params={**filters, "limit": 1})
                assert found.status_code == 200, found.text
                payload = found.json()
                assert [item["id"] for item in payload["items"]] == [rep.id]
                assert payload["total"] == payload["pages"] == 1
            empty_page = await client.get("users", params={"name": "REP_", "page": 2, "limit": 1})
            assert empty_page.json()["items"] == [] and empty_page.json()["total"] == 1
            for filters in ({"phone": "---"}, {"user_id": 0}, {"role": "invalid"}):
                assert (await client.get("users", params=filters)).status_code == 422
            for member, users_status, hcps_status in ((manager, 200, 200), (compliance, 200, 200)):
                role_login = await client.post("auth/login", data={"username": member.email, "password": password})
                assert role_login.status_code == 200
                headers = {"Authorization": f"Bearer {role_login.json()['access_token']}"}
                assert (await client.get("users/me", headers=headers)).status_code == 200
                assert (await client.get("users", headers=headers)).status_code == users_status
                for filters in ({"name": "rep"}, {"is_active": "false"}):
                    assert (await client.get("users", headers=headers, params=filters)).status_code == 403
                assert (await client.get("hcps", headers=headers)).status_code == hcps_status
                allowed = member.role == "compliance_officer"
                assert (await client.get("audit", headers=headers)).status_code == (200 if allowed else 403)
                assert (await client.get("mail/deliveries", headers=headers)).status_code == (200 if allowed else 403)
                if member.role == "sales_manager":
                    manager_headers = headers
                if allowed:
                    compliance_headers = headers
                    directory = (await client.get("users", headers=headers)).json()["items"]
                    assert set(directory[0]) == {"id", "name", "role", "is_active"}
                    assert (await client.get("mail/deliveries?kind=reset", headers=headers)).status_code == 403
                    assert (await client.post("followups", headers=headers, json={})).status_code == 403
                    product = await client.post("products", json={"name": "Test catalog entry", "pricing": "INR 100"})
                    assert product.status_code == 201, product.text
                    product_id = product.json()["id"]
                    reviewed = await client.put(f"products/{product_id}/compliance", headers=headers,
                                                json={"status": "approved", "version": 1})
                    assert reviewed.status_code == 200, reviewed.text
                    from base64 import b64encode
                    from io import BytesIO
                    from PIL import Image

                    image = BytesIO()
                    Image.new("RGB", (32, 32), "blue").save(image, "PNG")
                    photo = b64encode(image.getvalue()).decode()
                    assert (await client.put(f"products/{product_id}", headers=headers,
                                             json={"name": "Forbidden", "photo": photo})).status_code == 403
                    invalid = await client.put(f"products/{product_id}", json={"name": "Invalid", "version": 2, "photo": "not-image"})
                    assert invalid.status_code == 422
                    edited = await client.put(f"products/{product_id}", json={"name": "Revised catalog item", "version": 2, "photo": photo, "brochure_url": "https://catalog.example.org/product.pdf"})
                    assert edited.status_code == 200, edited.text
                    catalog = await client.get("products?q=revised&status=pending_review", headers=headers)
                    assert [(item["id"], item["has_photo"]) for item in catalog.json()["items"]] == [(product_id, True)]
                    by_id = await client.get("products", params={"q": f"#{product_id}"}, headers=headers)
                    assert [item["id"] for item in by_id.json()["items"]] == [product_id]
                    stored = await client.get(f"products/{product_id}/photo", headers=headers)
                    assert stored.status_code == 200 and stored.json()["image"].startswith("/9j/")
                    item = catalog.json()["items"][0]
                    assert item["version"] == 3 and item["pricing"] == "INR 100"
                    url = f"products/{product_id}"
                    stale = await client.put(url + "/compliance", headers=headers,
                                             json={"version": 2, "status": "approved"})
                    assert stale.status_code == 409
                    assert (await client.put(url, json={"version": 2, "name": "Old"})).status_code == 409
                    assert (await client.get(url + "/photo?version=2")).status_code == 404
                    assert (await client.put(url + "/compliance", headers=headers,
                                             json={"version": 3, "status": "rejected", "remark": " "})).status_code == 422
                    assert (await client.post("products", json={"name": " revised CATALOG item "})).status_code == 409
                    assert (await client.post("products", json={"name": "x", "status": "approved"})).status_code == 422
                    assert (await client.get("products/999999999999/photo")).status_code == 422
                    approved = await client.put(f"products/{product_id}/compliance", headers=headers,
                                                json={"status": "approved", "version": 3, "remark": "Internal review"})
                    assert approved.status_code == 200
                    same = await client.put(url, json={"name": item["name"], "version": 4})
                    assert same.json()["status"] == "approved" and same.json()["version"] == 4
                    draft = await client.post("products", json={"name": "Unapproved catalog item", "photo": photo})
                    assert draft.status_code == 201
                    draft_product_id = draft.json()["id"]
                    draft_url = f"products/{draft_product_id}"
                    assert (await client.put(draft_url, json={"name": "Unapproved catalog item",
                            "remove_photo": True, "version": 1})).status_code == 200
                    assert (await client.get(draft_url + "/photo")).status_code == 404
                    exact = await client.get("products", params={"q": f"Product ID {product_id}"})
                    assert exact.json()["items"][0]["id"] == product_id
                    assert (await client.post("products", headers=headers, json={"name": "Blocked"})).status_code == 403
            logout = await client.post("auth/logout", json={"refresh_token": tokens["refresh_token"]})
            assert logout.status_code == 200
            assert (await client.get("users")).status_code == 401
            login = await client.post("auth/login", data={"username": email, "password": password})
            assert login.status_code == 200
            fresh_tokens = login.json()
            assert fresh_tokens["access_token"] != tokens["access_token"]
            client.headers["Authorization"] = f"Bearer {fresh_tokens['access_token']}"
            assert (await client.get("users")).status_code == 200
            rep_login = {"username": rep.email, "password": password}
            rep_tokens = (await client.post("auth/login", data=rep_login)).json()
            assert (await client.post(f"users/{rep.id}/deactivate")).status_code == 204
            inactive = await client.get("users", params={"user_id": rep.id, "is_active": "false"})
            assert inactive.status_code == 200 and inactive.json()["total"] == 1
            assert [item["id"] for item in inactive.json()["items"]] == [rep.id]
            active = await client.get("users", params={"user_id": rep.id, "is_active": "true"})
            assert active.status_code == 200 and active.json()["total"] == 0
            inactive_only = await client.get("users", params={"is_active": "false"})
            assert inactive_only.status_code == 200
            assert any(item["id"] == rep.id for item in inactive_only.json()["items"])
            assert all(item["is_active"] is False for item in inactive_only.json()["items"])
            assert (await client.post("auth/login", data=rep_login)).status_code == 401
            assert (await client.post(f"users/{rep.id}/activate")).status_code == 204
            active = await client.get("users", params={"user_id": rep.id, "is_active": "true"})
            assert active.status_code == 200 and active.json()["total"] == 1
            inactive = await client.get("users", params={"user_id": rep.id, "is_active": "false"})
            assert inactive.status_code == 200 and inactive.json()["total"] == 0
            assert (await client.get("users/me", headers={
                "Authorization": f"Bearer {rep_tokens['access_token']}",
            })).status_code == 401
            fresh_rep = await client.post("auth/login", data=rep_login)
            assert fresh_rep.status_code == 200
            rep_access = fresh_rep.json()["access_token"]
            assert (await client.post("specializations", json={"name": "Geriatrics"}, headers={
                "Authorization": f"Bearer {rep_access}",
            })).status_code == 403
            added_specialization = await client.post("specializations", json={"name": "Geriatrics"})
            assert added_specialization.status_code == 201, added_specialization.text
            assert (await client.post("specializations", json={"name": " geriatrics "})).status_code == 409
            matches = await client.get("specializations", params={"query": "GERI"})
            assert matches.json() == [added_specialization.json()]
            cardiology = (await client.get("specializations", params={"query": "cardiology"})).json()[0]
            urology = (await client.get("specializations", params={"query": "urology"})).json()
            urology_id = next(item["id"] for item in urology if item["name"] == "Urology")
            new_hcp = await client.post("hcps", json={"name": "Dr Catalog", "email": "catalog@gmail.com"})
            assert new_hcp.status_code == 200, new_hcp.text
            assert new_hcp.json()["specialty"] is None and new_hcp.json()["specializations"] == []
            catalog_hcp_path = f"hcps/{new_hcp.json()['id']}"
            selected = [cardiology["id"], added_specialization.json()["id"], urology_id]
            updated = await client.patch(catalog_hcp_path, json={"specialization_ids": selected})
            assert updated.status_code == 200, updated.text
            assert [item["id"] for item in updated.json()["specializations"]] == selected
            assert [item["id"] for item in (await client.get(catalog_hcp_path)).json()["specializations"]] == selected
            results = (await client.get("hcps", params={"keyword": "geriatrics"})).json()
            assert [item["id"] for item in results["items"]] == [new_hcp.json()["id"]]
            assert (await client.patch(catalog_hcp_path, json={"specialization_ids": [999999]})).status_code == 422
            assert (await client.patch(catalog_hcp_path, json={"specialization_ids": []})).json()["specializations"] == []
            assert (await client.delete(catalog_hcp_path)).status_code == 200
            forged_tool_headers = {"Authorization": f"Bearer {rep_access}", "X-CRM-Tool": "forged"}
            assert (await client.patch(f"users/{admin.id}/role", json={"role": "field_representative"},
                                       headers=forged_tool_headers)).status_code == 403
            assert (await client.post(f"users/{rep.id}/activate", headers={
                "Authorization": f"Bearer {rep_access}",
            })).status_code == 403
            hcp_fields = {"name": "Test", "specialty": "Cardiology", "phone": "1234567890"}
            assert (await client.post("hcps", json=hcp_fields)).status_code == 422
            for invalid_email in ("invalid@", "doctor@example.org", "doctor@gmail.com.example.org", "gmail.comraju@gmail.com"):
                invalid = await client.post("hcps", json={**hcp_fields, "email": invalid_email})
                assert invalid.status_code == 422
            hcp = await client.post("hcps", json={
                **hcp_fields, "email": "doctor@GMAIL.COM", "specialization_ids": selected,
            })
            assert hcp.status_code == 200
            assert hcp.json()["email"] == "doctor@gmail.com"
            assert [item["id"] for item in hcp.json()["specializations"]] == selected
            hid = hcp.json()["id"]
            for fields in (
                {"phone": "call9876543210"},
                {"phone": "123"},
                {"name": "9876543210"},
                {"specialty": "doctor@gmail.com"},
                {"organization": "12345"},
            ):
                assert (await client.post("hcps", json={**hcp_fields, "email": "doctor@gmail.com", **fields})).status_code == 422
                assert (await client.patch(f"hcps/{hid}", json=fields)).status_code == 422
            assert (await client.put(f"hcps/{hid}", json={**hcp_fields, "phone": "ABC123"})).status_code == 422
            formatted = await client.patch(f"hcps/{hid}", json={
                "name": "Dr. O’Neil", "phone": "+919876543210",
                "specialty": "ENT / Head & Neck", "organization": "City Hospital 2",
            })
            assert formatted.status_code == 200 and formatted.json()["phone"] == "+919876543210"
            assert (await client.patch(f"hcps/{hid}", json={"phone": hcp_fields["phone"]})).status_code == 200
            assert (await client.patch(f"hcps/{hid}", json={"email": "doctor@example.org"})).status_code == 422
            assert (await client.put(f"hcps/{hid}", json={**hcp_fields, "email": "doctor@example.org"})).status_code == 422
            edited = await client.patch(f"hcps/{hid}", json={"specialty": "Neurology"})
            assert edited.status_code == 200
            assert edited.json()["phone"] == "+911234567890"
            page = (await client.get("hcps", params={"limit": 1})).json()
            assert page["page"] == 1 and page["limit"] == 1 and len(page["items"]) == 1
            wa = "http://test/api/v2/whatsapp"
            template = (await client.get(wa + "/templates")).json()[0]
            wa_record = wa + f"/hcps/{hid}"
            params = {"template_id": template["id"]}
            assert (await client.get(wa_record + "/preview", params=params, headers=forged_tool_headers)).status_code == 404
            manager_preview = await client.get(wa_record + "/preview", params=params, headers=manager_headers)
            assert manager_preview.status_code == 200
            assert (await client.get(wa_record + "/preview", params=params, headers=compliance_headers)).status_code == 403
            assert (await client.post(wa + "/templates", json={"name": "Test", "body": "Hello"},
                                      headers=manager_headers)).status_code == 403
            assigned = await client.patch(f"hcps/{hid}/assignment", json={"assigned_to": rep.id})
            assert assigned.status_code == 200
            draft = await client.get(wa_record + "/preview", params=params, headers=forged_tool_headers)
            assert draft.status_code == 200, draft.text
            intent = {**params, "fingerprint": draft.json()["fingerprint"], "request_id": str(uuid4())}
            first_link = await client.post(wa_record + "/open", json=intent, headers=forged_tool_headers)
            retry_link = await client.post(wa_record + "/open", json=intent, headers=forged_tool_headers)
            assert first_link.status_code == 200, first_link.text
            assert first_link.json() == retry_link.json()
            assert first_link.json()["url"].startswith("https://wa.me/")
            activity = (await client.get(wa_record + "/activities", headers=forged_tool_headers)).json()
            assert len(activity) == 1 and activity[0]["actor_name"] == rep.name
            assert (await client.get(wa + "/hcps/999999999999/activities")).status_code == 422
            template_data = {"name": "Review test", "body": "Hello {{hcp_name}}"}
            assert (await client.post(wa + "/templates", json=template_data, headers=forged_tool_headers)).status_code == 403
            assert (await client.post(wa + "/templates", json={**template_data, "body": "{{invalid}}"})).status_code == 422
            new_template = (await client.post(wa + "/templates", json=template_data)).json()["id"]
            new_preview = (await client.get(wa_record + "/preview", params={"template_id": new_template})).json()
            historical = await client.post(wa_record + "/open", json={
                "template_id": new_template, "fingerprint": new_preview["fingerprint"], "request_id": str(uuid4()),
            })
            assert historical.status_code == 200, historical.text
            updated = {**template_data, "version": 1, "body": "Welcome {{hcp_name}}"}
            template_url = wa + f"/templates/{new_template}"
            assert (await client.put(template_url, json=updated)).status_code == 200
            assert (await client.put(template_url, json=updated)).status_code == 409
            stale = {**intent, "template_id": new_template, "fingerprint": new_preview["fingerprint"]}
            assert (await client.post(wa_record + "/open", json=stale)).status_code == 409
            assert (await client.put(template_url, json={**updated, "version": 2, "active": False})).status_code == 200
            assert (await client.get(wa_record + "/preview", params={"template_id": new_template})).status_code == 404
            assert (await client.delete(template_url, params={"version": 3}, headers=forged_tool_headers)).status_code == 403
            assert (await client.delete(template_url, params={"version": 2})).status_code == 409
            assert (await client.delete(template_url, params={"version": 3})).status_code == 204
            assert new_template not in [item["id"] for item in (await client.get(wa + "/templates")).json()]
            assert (await client.put(template_url, json={**updated, "version": 4})).status_code == 409
            assert any(row["template_id"] == new_template for row in (await client.get(wa_record + "/activities")).json())
            assert assigned.json()["assigned_to_name"] == rep.name
            assert (await client.get(f"hcps/{hid}")).json()["assigned_to_name"] == rep.name
            assert any(row["id"] == hid and row["assigned_to_name"] == rep.name
                       for row in (await client.get("hcps")).json()["items"])
            sensitive_outcome = "Brochure discussion. Patient Maya Example, email maya.private@example.org, ID MRN778812."
            data = {"hcp_id": hid, "subject": "Follow-up visit", "interaction_type": "Meeting",
                    "details": {"outcomes": sensitive_outcome}}
            assert (await client.post("interactions", json={**data, "notes": "x" * 64001})).status_code == 422
            key = {"Idempotency-Key": str(uuid4())}
            assert (await client.post("interactions", json={**data, "product_ids": [True]})).status_code == 422
            unavailable = await client.post("interactions", json={**data, "product_ids": [draft_product_id]})
            assert unavailable.status_code == 422
            created = await client.post("interactions", json={**data, "product_ids": [product_id]}, headers=key)
            assert created.status_code == 200
            replay = await client.post("interactions", json={**data, "product_ids": [product_id]}, headers=key)
            assert replay.json()["id"] == created.json()["id"]
            iid = created.json()["id"]
            from app.modules.communication import drafting, service as whatsapp_service

            draft_path = wa_record + "/draft"
            with monkeypatch.context() as draft_disabled:
                draft_disabled.setattr(whatsapp_service.settings, "WHATSAPP_AI_ENABLED", False)
                assert (await client.post(draft_path)).status_code == 404
            with monkeypatch.context() as draft_checks:
                draft_checks.setattr(whatsapp_service.settings, "WHATSAPP_AI_ENABLED", True)
                generator = AsyncMock(return_value="Thanks for discussing the product.")
                draft_checks.setattr(drafting.client, "generate_text", generator)
                blocked = await client.post(draft_path, headers=compliance_headers)
                assert blocked.status_code == 403
                generator.return_value = "Hi,\n\nHappy to introduce our products."
                no_context = await client.post(draft_path, headers=forged_tool_headers, json={"language": "English"})
                assert no_context.status_code == 200, no_context.text
                assert no_context.json()["has_prior_interaction"] is False
                assert '"has_prior_interaction": false' in generator.await_args.args[0]
                assert generator.await_args.args[1] == drafting.INTRODUCTION_PROMPT
                assert "initial introduction" in generator.await_args.args[0]
                assert "\n\nHi," not in no_context.json()["message"]
                assert "Revised catalog item" not in generator.await_args.args[0]
                generator.reset_mock()
                generator.return_value = "Thanks for discussing the product."
                options = (await client.get(wa + "/options")).json()
                assert "French" in options["draft_languages"]
                assert "brochure_url" in options["template_fields"]
                assert (await client.post(draft_path, json={"language": "Unknown language"})).status_code == 422
                generator.assert_not_awaited()
                draft_response = await client.post(draft_path, json={"language": "French"})
                assert draft_response.status_code == 200, draft_response.text
                prompt = generator.await_args.args[0]
                assert '"language": "French"' in prompt
                assert draft_response.json()["message"].startswith("Bonjour ")
                assert "Revised catalog item" in prompt
                assert "educational materials" in prompt
                for private_value in ("Maya Example", "maya.private@example.org", "MRN778812", "987654"):
                    assert private_value not in prompt
                assert (await client.get(f"interactions/{iid}")).json()["details"]["outcomes"] == sensitive_outcome
                draft = draft_response.json()
                draft_payload = {
                    "recipient_token": draft["recipient_token"],
                    "message": "Edited follow-up message",
                    "request_id": str(uuid4()),
                }
                assert (await client.post(draft_path + "/open", json={**draft_payload,
                    "recipient_token": "a" * 64})).status_code == 409
                opened = await client.post(draft_path + "/open", json=draft_payload)
                assert opened.status_code == 200, opened.text
                assert "Edited+follow-up+message" in opened.json()["url"]
                assert (await client.post(draft_path + "/open", json=draft_payload)).json() == opened.json()
                assert (await client.post(draft_path + "/open", json={**draft_payload,
                    "message": "Different"})).status_code == 409
                activity = (await client.get(wa_record + "/activities")).json()
                assert activity[0]["template_id"] is None and activity[0]["template_version"] is None
                generator.side_effect = TimeoutError()
                assert (await client.post(draft_path)).status_code == 503
                assert (await client.get(wa_record + "/preview", params=params)).status_code == 200
            history = (await client.get("audit?action=INSERT")).json()
            assert any(event["resource"] == "interactions" and event["record_id"] == iid
                       and event["changes"]["discussed_products"]["new"] == created.json()["discussed_products"]
                       for event in history)
            reviewed = await client.put(f"interactions/{iid}/compliance", headers=compliance_headers,
                                        json={"status": "flagged", "remark": "Review requested"})
            assert reviewed.status_code == 200, reviewed.text
            flagged = await client.get("interactions?compliance_status=flagged", headers=compliance_headers)
            assert iid in [item["id"] for item in flagged.json()["items"]]
            assert (await client.get(f"interactions/{iid}/compliance", headers={"Authorization": f"Bearer {rep_access}"})).status_code == 403
            audit = await client.get("audit?role=compliance_officer", headers=compliance_headers)
            assert any(row["resource"] == "interaction_reviews" for row in audit.json())
            tools = {tool.name: tool for tool in get_hcp_tools()}
            admin_config = {"configurable": {"__crm_access_token": fresh_tokens["access_token"]}}
            rep_config = {"configurable": {"__crm_access_token": rep_access}}
            due_date = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
            with monkeypatch.context() as patch_client:
                patch_client.setattr("httpx.AsyncClient", partial(
                    AsyncClient, transport=ASGITransport(app=app),
                ))
                async def invoke(name, args, config=admin_config):
                    return await tools[name].ainvoke(args, config=config)

                products = await invoke("search_products", {"name": "catalog item"}, rep_config)
                assert [(item["id"], item["remark"]) for item in products["data"]["items"]] == [(product_id, "")]
                hcp_result = await invoke("search_hcp", {"hcp_id": hid}, rep_config)
                assert hcp_result["data"]["id"] == hid
                hidden = await invoke("summarize_interaction", {"interaction_id": iid}, rep_config)
                assert hidden["status"] == 404
                visible = await invoke("summarize_interaction", {"interaction_id": iid})
                assert visible["data"]["subject"] == data["subject"]
                history = await invoke("interaction_history", {"hcp_id": hid, "limit": 1}, rep_config)
                assert history["data"]["items"] == [] and history["data"]["limit"] == 1
                search = await invoke("search_interaction", {"subject": data["subject"], "limit": 1})
                assert [item["id"] for item in search["data"]["items"]] == [iid]
                rejected = await invoke(
                    "edit_interaction", {"interaction_id": iid, "subject": "Forbidden"}, rep_config,
                )
                assert rejected["success"] is False
                rejected = await invoke("follow_up", {"interaction_id": iid, "due_date": due_date}, rep_config)
                assert rejected["status"] == 404
                logged = await invoke(
                    "log_interaction",
                    {"hcp_id": hid, "subject": "Tool call", "interaction_type": "call", "notes": "Clear me",
                     "product_ids": [product_id],
                     "details": {"topics": "Product discussion", "outcomes": "Requested information"}},
                    rep_config,
                )
                assert logged["data"]["user_id"] == rep.id
                logged_id = logged["data"]["id"]
                edited = await invoke("edit_interaction", {"interaction_id": logged_id, "clear_notes": True, "sentiment": "positive"}, rep_config)
                assert edited["data"]["notes"] is None
                assert edited["data"]["details"]["sentiment"] == "positive"
                assert edited["data"]["details"]["topics"] == "Product discussion"
                summary_source = await invoke("summarize_interaction", {"interaction_id": logged_id}, rep_config)
                assert summary_source["data"]["details"]["outcomes"] == "Requested information"
                assert edited["data"]["subject"] == "Tool call"
                assert edited["data"]["discussed_products"] == [{"id": product_id, "name": "Revised catalog item"}]
                assert summary_source["data"]["discussed_products"] == edited["data"]["discussed_products"]
                scheduled = await invoke("follow_up", {"interaction_id": logged_id, "due_date": due_date}, rep_config)
                assert scheduled["data"]["assigned_to"] == rep.id
            patch = {"notes": "First edit", "expected_updated_at": created.json()["updated_at"]}
            assert (await client.patch(f"interactions/{iid}", json=patch,
                                       headers={"X-CRM-Tool": "forged"})).status_code == 200
            patch["notes"] = "Stale edit"
            assert (await client.patch(f"interactions/{iid}", json=patch)).status_code == 409
            from app.modules.interaction.sentiment import groq_client
            with monkeypatch.context() as ai:
                quote = "Doctor liked it but was concerned about pricing."
                preview = "interactions/sentiment"
                payload = {"notes": quote}
                provider = AsyncMock(return_value='{"suggestion":{"value":"mixed","quote":"' + quote + '"}}')
                ai.setattr(groq_client, "generate_text", provider)
                assert (await client.post(preview, json=payload, headers=compliance_headers)).status_code == 403
                result = await client.post(preview, json=payload)
                assert result.json()["suggestion"]["value"] == "mixed", result.text
                assert (await client.post(preview, json={"notes": "Doctor asked."})).json()["suggestion"] is None
                provider.return_value = "invalid"
                assert (await client.post(preview, json=payload)).status_code == 503
                provider.side_effect = TimeoutError()
                assert (await client.post(preview, json=payload)).status_code == 503
            from app.workers import summaries
            monkeypatch.setattr(summaries, "SessionLocal", sessions)
            monkeypatch.setattr(summaries, "summarize_notes", AsyncMock(return_value="Visit summary"))
            assert await summaries.summarize_next_meeting()
            assert (await client.get(f"interactions/{iid}")).json()["meeting_summary"] == "Visit summary"
            from app.api.v1 import interactions as interactions_api
            generate = AsyncMock(return_value="On-demand summary")
            monkeypatch.setattr(interactions_api, "summarize_notes", generate)
            pending_meeting = await client.post("interactions", json={
                **data, "product_ids": [product_id], "details": {"topics": "Discussed a demo", "sentiment": "positive",
                    "attendees": ["Alex"], "materials": ["Leaflet"], "samples": [{"name": "Demo", "quantity": 2}]},
            })
            meeting_id = pending_meeting.json()["id"]
            assert pending_meeting.json()["meeting_summary"] is None
            path = f"interactions/{meeting_id}/summary"
            assert (await client.post(path, headers=forged_tool_headers)).status_code == 404
            assert (await client.post(path)).json()["meeting_summary"] == "On-demand summary"
            assert (await client.get(f"interactions/{meeting_id}")).json()["meeting_summary"] == "On-demand summary"
            assert (await client.post(path)).status_code == 200
            generate.assert_awaited_once()
            import json as summary_json
            facts = summary_json.loads(generate.await_args.args[1])
            assert facts["discussed_products"][0]["id"] == product_id
            assert facts["details"]["samples"][0]["quantity"] == 2
            assert facts["details"]["attendees"] == ["Alex"]
            assert summary_json.loads(summaries.summarize_notes.await_args.args[1])["discussed_products"][0]["id"] == product_id
            latest = (await client.get(f"interactions/{meeting_id}")).json()
            changed = await client.patch(f"interactions/{meeting_id}", json={
                "expected_updated_at": latest["updated_at"], "product_ids": [],
            })
            assert changed.json()["meeting_summary"] is None
            assert (await client.delete(f"hcps/{hid}")).status_code == 409
            followup = {"interaction_id": iid, "assigned_to": admin.id, "due_date": datetime.now(timezone.utc).isoformat()}
            assert (await client.post("followups", json={**followup, "notes": "x" * 12001})).status_code == 422
            first, retry = await asyncio.gather(*(
                client.post("followups", json=followup, headers=key) for _ in range(2)
            ))
            assert first.status_code == retry.status_code == 200
            assert first.json()["id"] == retry.json()["id"]
            followup_id = first.json()["id"]
            completed = await client.patch(f"followups/{followup_id}", json={"status": "completed"})
            assert completed.status_code == 200
            assert completed.json()["assigned_to"] == admin.id
            assert completed.json()["due_date"] == first.json()["due_date"]
            assert (await client.patch(f"followups/{followup_id}", json={"status": "pending"})).status_code == 200
            for resource in ("users", "hcps", "interactions", "followups"):
                first_page = (await client.get(resource, params={"page": 1, "limit": 1})).json()
                second_page = (await client.get(resource, params={"page": 2, "limit": 1})).json()
                assert first_page["total"] == second_page["total"]
                assert len(first_page["items"]) == 1
                if first_page["total"] > 1:
                    assert first_page["items"][0]["id"] < second_page["items"][0]["id"]
                else:
                    assert second_page["items"] == []
                assert (await client.get(resource, params={"limit": 51})).status_code == 422
            conflict = await client.post("followups", json={**followup, "notes": "Different"}, headers=key)
            assert conflict.status_code == 409
            assert (await client.post("followups", json={**followup, "assigned_to": 2147483647})).status_code == 422
            events = await client.get("audit")
            assert any(event["changes"].get("assigned_to") == {"old": None, "new": rep.id}
                       and event["actor_id"] == admin.id and event["record_id"] == hid
                       and event["resource"] == "hcps" for event in events.json())
            assert any(event["changes"].get("notes") == {"changed": True}
                       and event["source"] == "api" and event["record_id"] == iid
                       and event["resource"] == "interactions" for event in events.json())
            assert any(event["changes"].get("status") == {"old": None, "new": "pending"}
                       and event["resource"] == "followups" for event in events.json())
            assert any(event["actor_id"] == admin.id and event["resource"] == "interactions"
                       and event["record_id"] == iid for event in events.json())
            brochure = next(row for row in (await client.get(wa + "/brochures")).json() if row["id"] == product_id)
            selection = {"product_id": product_id, "product_version": brochure["version"]}
            enriched = await client.post(wa + "/templates", json={
                "name": "Product template", "body": "{{hcp_name}} | {{hcp_specializations}} | {{assigned_rep_name}} | {{product_name}} | {{brochure_url}} | {{last_interaction_date}}",
            })
            assert enriched.status_code == 201, enriched.text
            enriched_params = {"template_id": enriched.json()["id"]}
            assert (await client.get(wa_record + "/preview", params=enriched_params)).status_code == 422
            enriched_preview = await client.get(wa_record + "/preview", params={**enriched_params, **selection})
            assert enriched_preview.status_code == 200, enriched_preview.text
            rendered = enriched_preview.json()["message"]
            assert rep.name in rendered and brochure["name"] in rendered
            assert rendered.count(brochure["brochure_url"]) == 1
            assert "{{" not in rendered
            prepared = (await client.get(wa_record + "/preview", params={**params, **selection}, headers=manager_headers)).json()
            assert prepared["message"].endswith(brochure["brochure_url"])
            share = {**intent, **selection, "fingerprint": prepared["fingerprint"], "request_id": str(uuid4())}
            assert (await client.post(wa_record + "/open", json={**share, "product_version": 1}, headers=manager_headers)).status_code == 409
            response = await client.post(wa_record + "/open", json=share, headers=manager_headers)
            assert response.status_code == 200, response.text
            link = response.json()
            from urllib.parse import parse_qs, urlparse
            assert parse_qs(urlparse(link["url"]).query)["text"] == [prepared["message"]]
            confirm = wa_record + f"/activities/{link['activity_id']}/confirm"
            decision = {"sent": True, "create_followup": True}
            assert (await client.post(confirm, json=decision, headers=compliance_headers)).status_code == 403
            assert (await client.post(confirm, json=decision, headers=forged_tool_headers)).status_code == 404
            for response in await asyncio.gather(*(client.post(confirm, json=decision, headers=manager_headers) for _ in range(2))):
                assert response.json() == {"event": "sent_with_followup"}
            assert (await client.post(confirm, json={"sent": False}, headers=manager_headers)).status_code == 409
            timeline = (await client.get("interactions", params={"hcp_id": hid, "subject": "WhatsApp Message Sent"})).json()
            assert timeline["total"] == 1
            message = timeline["items"][0]
            tasks = (await client.get("followups", params={"limit": 50})).json()["items"]
            reminders = [task for task in tasks if task["interaction_id"] == message["id"]]
            assert len(reminders) == 1 and reminders[0]["assigned_to"] == manager.id
            assert datetime.fromisoformat(reminders[0]["due_date"]) - datetime.fromisoformat(message["interaction_date"]) == timedelta(days=3)
            cancel = wa_record + f"/activities/{first_link.json()['activity_id']}/confirm"
            assert (await client.post(cancel, json={"sent": False}, headers=forged_tool_headers)).json() == {"event": "abandoned"}
            session_list = (await client.get("users/me/sessions")).json()
            profile = await client.patch("users/me", json={"phone": "+919876543210"})
            assert profile.status_code == 200
            assert (await client.get("users/me")).json()["phone"] == "+919876543210"
            assert (await client.patch("users/me", json={"phone": "invalid"})).status_code == 422
            assert sum(session["is_current"] for session in session_list) == 1
            rotated = await client.post("auth/refresh", json={"refresh_token": fresh_tokens["refresh_token"]})
            assert rotated.status_code == 200
            client.headers["Authorization"] = f"Bearer {rotated.json()['access_token']}"
            current_session = next(session for session in (await client.get("users/me/sessions")).json()
                                   if session["is_current"])
            assert current_session["last_used_at"] is not None

            from app.api.v1 import recovery
            monkeypatch.setattr(recovery.settings, "BREVO_API_KEY", SecretStr("test-key"))
            monkeypatch.setattr(recovery.settings, "MAIL_FROM", "sender@example.org")
            monkeypatch.setattr(recovery.settings, "PASSWORD_RESET_URL", "https://crm.test/reset")
            deliver = AsyncMock(return_value="reminder-test")
            with monkeypatch.context() as production:
                production.setattr(recovery.settings, "APP_ENV", "production")
                production.setattr(recovery.settings, "ALLOW_PUBLIC_REGISTRATION", None)
                blocked_signup = await client.post("auth/register", json={
                    "email": "signup@gmail.com", "password": "Registration123!", "name": "Signup",
                    "phone": "+919876543210",
                })
                assert blocked_signup.status_code == 403
                reset_attempt = {"token": "t" * 43, "new_password": "Another-password2!"}
                for attempt in range(6):
                    limited = await client.post("auth/reset-password", json=reset_attempt,
                                                headers={"X-Forwarded-For": f"192.0.2.{attempt + 1}"})
                assert limited.status_code == 429 and int(limited.headers["Retry-After"]) > 0
            from app.workers import tasks
            monkeypatch.setattr(tasks, "SessionLocal", sessions)
            monkeypatch.setattr(tasks, "send_mail", deliver)
            assert await tasks.send_due_reminder()
            assert not await tasks.send_due_reminder()
            visit = {**data, "notes": "Manual visit summary", "details": {
                "materials": ["Visit guide"],
                "samples": [{"name":"Demo", "quantity":2}]},
                "followups":[{"notes":"Send guide","due_date":due_date}]}
            visit_key = {"Idempotency-Key": str(uuid4())}
            saved = await client.post("interactions", json=visit, headers=visit_key)
            assert saved.status_code == 200
            replay = await client.post("interactions", json=visit, headers=visit_key)
            assert saved.json()["id"] == replay.json()["id"]
            assert (await client.get("interactions/catalog/materials?query=guide")).json() == ["Visit guide"]
            planned = (await client.get("followups")).json()["items"]
            assert sum(f["interaction_id"] == saved.json()["id"] for f in planned) == 1
            # Catalog removal must keep previously recorded product snapshots.
            historical = await client.post("interactions", json={**data, "product_ids": [product_id]})
            assert historical.status_code == 200, historical.text
            remove_url = f"products/{product_id}?version=4"
            for unauthorized in (manager_headers, compliance_headers, forged_tool_headers):
                assert (await client.delete(remove_url, headers=unauthorized)).status_code == 403
            assert (await client.delete(f"products/{product_id}?version=3")).status_code == 409
            assert (await client.delete(remove_url)).status_code == 204
            assert (await client.delete(remove_url)).status_code == 404
            assert not (await client.get("products", params={"q": f"#{product_id}"})).json()["items"]
            assert (await client.get(f"products/{product_id}/photo")).status_code == 404
            retained = await client.get(f"interactions/{historical.json()['id']}")
            assert retained.json()["discussed_products"] == historical.json()["discussed_products"]
            assert (await client.post("interactions", json={**data, "product_ids": [product_id]})).status_code == 422
            removals = (await client.get("audit", params={"action": "DELETE"})).json()
            assert any(event["resource"] == "products" and event["record_id"] == product_id and event["actor_id"] == admin.id for event in removals)
            assert (await client.post("auth/forgot-password", json={"email": email})).status_code == 202
            deliver.side_effect = httpx.ReadTimeout("response lost")
            assert await tasks.send_reset_email()
            first_link = deliver.await_args.args[2].splitlines()[-1]
            first_token = parse_qs(urlsplit(first_link).fragment)["token"][0]
            assert (await client.post("auth/reset-password/check", json={"token": first_token})).status_code == 200
            assert not await tasks.send_reset_email()
            async with sessions.begin() as db:
                await db.execute(text("UPDATE reset_mail_jobs SET available_at=now() WHERE user_id=:id"),
                                 {"id": admin.id})
            deliver.side_effect = None
            deliver.return_value = str(uuid4())
            assert await tasks.send_reset_email()
            link = deliver.await_args.args[2].splitlines()[-1]
            assert link == first_link
            monkeypatch.setattr(recovery.settings, "BREVO_WEBHOOK_SECRET", SecretStr("hook-test"))
            event = {"message-id": f"<{deliver.return_value}>", "event": "delivered"}
            assert (await client.post("mail/brevo", json=event)).status_code == 401
            for state in ("sent", "delivered", "error", "spam", "delivered", "deferred"):
                event["event"] = state
                assert (await client.post("mail/brevo", json=event,
                                          headers={"Authorization": "Bearer hook-test"})).status_code == 204
            async with sessions.begin() as db:
                receipt = (await db.execute(text("""
                    SELECT status, sent_at, error_at, complaint_at FROM mail_delivery WHERE message_id=:id
                """), {"id": deliver.return_value})).one()
                assert receipt.status == "delivered"
                assert receipt.sent_at and receipt.error_at and receipt.complaint_at
            deliveries = await client.get("mail/deliveries?kind=reset&status=delivered")
            assert deliveries.status_code == 200
            rows = deliveries.json()["items"]
            assert len(rows) == 1 and rows[0]["record_id"] == admin.id
            assert set(rows[0]) == {"kind", "record_id", "status", "last_activity",
                                    "sent_at", "error_at", "complaint_at"}
            assert (await client.get("mail/deliveries?kind=reminder&status=delivered")).json()["items"] == []
            token = parse_qs(urlsplit(link).fragment)["token"][0]
            reset = {"token": token, "new_password": "Another-password2!"}
            for _ in range(2):
                checked = await client.post("auth/reset-password/check", json={"token": token})
                assert checked.status_code == 200
                assert 0 < checked.json()["expires_in_seconds"] <= 1200
            async with sessions.begin() as db:
                await db.execute(text("""
                    UPDATE password_resets SET expires_at = now() - interval '3 days'
                    WHERE user_id = :user_id
                """), {"user_id": admin.id})
            assert (await client.post("auth/reset-password/check", json={"token": token})).status_code == 400
            assert (await client.post("auth/reset-password", json=reset)).status_code == 400
            assert (await client.get("users/me")).status_code == 200
            assert (await client.post("auth/forgot-password", json={"email": email})).status_code == 202
            deliver.return_value = str(uuid4())
            assert await tasks.send_reset_email()
            link = deliver.await_args.args[2].splitlines()[-1]
            reset["token"] = parse_qs(urlsplit(link).fragment)["token"][0]
            assert (await client.post("auth/reset-password", json=reset)).status_code == 200
            assert (await client.post("auth/reset-password", json=reset)).status_code == 400
            assert (await client.post("auth/reset-password/check", json={"token": reset["token"]})).status_code == 400
            assert (await client.get("users/me")).status_code == 401
            changed_login = await client.post("auth/login", data={"username": email, "password": reset["new_password"]})
            assert changed_login.status_code == 200
            client.headers["Authorization"] = f"Bearer {changed_login.json()['access_token']}"
            assert (await client.delete(f"users/{admin.id}")).status_code == 403
            async with sessions.begin() as db:
                promoted = Users(name="Promoted admin", email=f"{uuid4()}@example.org",
                                 password_hash=rep.password_hash, role="field_representative")
                active_unused = Users(name="Unused active user", email=f"{uuid4()}@example.org",
                                      password_hash="unused", is_active=True)
                db.add_all([promoted, active_unused])
            assert (await client.patch(f"users/{promoted.id}/role", json={"role": "admin"})).status_code == 200
            promoted_login = await client.post("auth/login", data={"username": promoted.email, "password": password})
            assert promoted_login.status_code == 200, promoted_login.text
            promoted_headers = {"Authorization": f"Bearer {promoted_login.json()['access_token']}"}
            initial = (await client.get(f"users/{admin.id}", headers=promoted_headers)).json()
            assert initial["is_protected_admin"] is True
            assert (await client.patch(f"users/{admin.id}/role", headers=promoted_headers,
                                       json={"role": "sales_manager"})).status_code == 403
            for action in ("activate", "deactivate"):
                assert (await client.post(f"users/{admin.id}/{action}", headers=promoted_headers)).status_code == 403
            assert (await client.delete(f"users/{admin.id}?delete_active=true", headers=promoted_headers)).status_code == 403
            assert (await client.delete(f"users/{active_unused.id}?delete_active=true", headers=promoted_headers)).status_code == 204
            assert (await client.get(f"users/{active_unused.id}")).status_code == 404
            assert (await client.delete(f"users/{rep.id}?delete_active=true")).status_code == 409
            assert (await client.get(f"users/{rep.id}")).json()["is_active"] is True
            assert (await client.delete(f"users/{rep.id}")).status_code == 409
            assert (await client.post(f"users/{rep.id}/deactivate")).status_code == 204
            assert (await client.delete(f"users/{rep.id}")).status_code == 409
            async with sessions.begin() as db:
                unused = Users(name="Retired", email=f"{uuid4()}@example.org",
                               password_hash="unused", is_active=False)
                db.add(unused)
            assert (await client.delete(f"users/{unused.id}")).status_code == 204
            assert (await client.get(f"users/{unused.id}")).status_code == 404
            assert any(e["action"] == "DELETE" and e["resource"] == "users"
                       and e["record_id"] == unused.id for e in (await client.get("audit")).json())
            changed = await client.post("auth/change-password", json={
                "current_password": reset["new_password"], "new_password": password, "confirm_password": password,
            })
            assert changed.status_code == 200
            assert (await client.get("users/me")).status_code == 401
    finally:
        await engine.dispose()

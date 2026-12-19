import asyncio
import io
import json
import os
import wave
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.agents.hcp_agent.voice import groq_client
from app.core.security import hash_password
from app.db.database import get_db
from app.integrations.groq import LLMConfigurationError
from app.integrations.llm import LLMProviderError
from app.integrations.transcription import TranscriptionError
from app.main import app
from app.modules.auth.models import Users
from app.modules.hcp.models import HCP
from app.modules.interaction import voice_service
from app.modules.interaction.models import Interaction, VoiceDraft

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(not os.getenv("CRM_TEST_DATABASE_URL"), reason="requires isolated PostgreSQL"),
]

ROOT = "interactions/voice-drafts"
DUE = "2030-12-10T10:00:00Z"
TRANSCRIPT = "Product A. Shared Product A samples. Already sent the product guide. Send the slide deck."
PROPOSAL = {
    "subject": {"value": "Product A", "quote": "Product A"},
    "summary": [{"quote": "Shared Product A samples"}],
    "samples": [{"name": "Product A", "quote": "Shared Product A samples"}],
    "facts": [{"kind": "product", "text": "Product A", "quote": "Product A"}],
    "commitments": [
        {"notes": "sent the product guide", "quote": "Already sent the product guide", "status": "completed"},
        {"notes": "Send the slide deck", "quote": "Send the slide deck", "responsible": "representative"},
    ],
}


def wav():
    output = io.BytesIO()
    with wave.open(output, "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", ""))
        stream.writeframes(bytes(320))
    return output.getvalue()


@pytest_asyncio.fixture
async def voice(monkeypatch):
    engine = create_async_engine(os.environ["CRM_TEST_DATABASE_URL"])
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def test_db():
        async with sessions() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, test_db)
    transcribe = AsyncMock(return_value=TRANSCRIPT)
    extract = AsyncMock(return_value=json.dumps(PROPOSAL))
    monkeypatch.setattr(voice_service, "transcribe", transcribe)
    monkeypatch.setattr(groq_client, "generate_text", extract)
    password = "Voice-test-Test18!"
    hashed = await hash_password(password)
    try:
        async with sessions.begin() as db:
            users = [Users(name=role, role=role, email=f"{uuid4()}@example.org", password_hash=hashed)
                     for role in ("field_representative", "field_representative", "admin", "compliance_officer")]
            db.add_all(users)
            await db.flush()
            hcps = [HCP(name="Voice HCP", specialty="Cardiology", assigned_to=user.id) for user in users[:2]]
            db.add_all(hcps)
        transport = ASGITransport(app=app, client=("test-" + uuid4().hex, 443))
        async with AsyncClient(transport=transport, base_url="http://test/api/v1/") as client:
            auth = []
            for user in users:
                login = await client.post("auth/login", data={"username": user.email, "password": password})
                assert login.status_code == 200
                auth.append({"Authorization": "Bearer " + login.json()["access_token"]})
            yield client, sessions, users, hcps, auth, transcribe, extract
    finally:
        await engine.dispose()


async def register(client, hcp, auth, target=None):
    response = await client.post(ROOT, headers=auth, json={
        "hcp_id": hcp.id, "interaction_id": target, "consent_confirmed": True, "request_id": str(uuid4()),
    })
    assert response.status_code == 201, response.text
    return f"{ROOT}/{response.json()['id']}"


async def process(client, path, auth, content=None, mime="audio/wav"):
    return await client.post(path + "/process", headers=auth,
                             files={"file": ("meeting.wav", wav() if content is None else content, mime)})


async def review(client, path, auth, revision, interaction, tasks):
    return await client.patch(path, headers=auth, json={
        "revision": revision, "interaction": interaction, "followups": tasks,
    })


async def seed_existing(client, user, hcp, auth):
    response = await client.post("interactions", headers=auth, json={
        "hcp_id": hcp.id, "subject": "Prior visit", "interaction_type": "meeting",
        "notes": "Preserve my notes", "details": {"samples": [{"name": "Product A", "quantity": 5}], "sentiment": "neutral"},
    })
    assert response.status_code == 200
    record = response.json()
    response = await client.post("followups", headers=auth, json={
        "interaction_id": record["id"], "assigned_to": user.id, "notes": "Send the product guide", "due_date": DUE,
    })
    assert response.status_code == 200
    return record, response.json()


async def test_voice_consent_scope_upload_limits_and_revocation(voice):
    client, sessions, users, hcps, auth, transcribe, extract = voice
    rep, other, admin, compliance = auth
    assert (await process(client, ROOT + "/2147483647", rep)).status_code == 404
    invalid = {"hcp_id": hcps[0].id, "request_id": str(uuid4()), "consent_confirmed": False}
    assert (await client.post(ROOT, headers=rep, json=invalid)).status_code == 422
    invalid["consent_confirmed"] = True
    assert (await client.post(ROOT, headers=other, json=invalid)).status_code == 404
    assert (await client.post(ROOT, headers=compliance, json=invalid)).status_code == 403
    created = await client.post(ROOT, headers=rep, json=invalid)
    assert created.status_code == 201
    assert (await client.post(ROOT, headers=rep, json=invalid)).json() == created.json()
    path = f"{ROOT}/{created.json()['id']}"
    assert created.headers["Cache-Control"] == "no-store"
    assert (await client.get(path, headers=other)).status_code == 404
    assert (await client.get(path, headers=admin)).status_code == 404
    assert (await process(client, path, other)).status_code == 404
    assert (await client.delete(path + "/consent", headers=other)).status_code == 404
    assert (await process(client, path, rep, content=b"", mime="audio/wav")).status_code == 422
    assert (await process(client, path, rep, mime="text/html")).status_code == 415
    assert (await process(client, path, rep, content=b"RIFFfake")).status_code == 415
    assert (await process(client, path, rep, content=b"x" * (5 * 1024 * 1024 + 1))).status_code == 413
    assert (await client.delete(path + "/consent", headers=rep)).status_code == 204
    assert (await process(client, path, rep)).status_code == 409
    transcribe.assert_not_awaited()
    extract.assert_not_awaited()
    events = (await client.get("audit", headers=admin)).json()
    assert any(e["resource"] == "voice_drafts" and e["action"] == "WITHDRAW" and
               e["record_id"] == created.json()["id"] and e["actor_id"] == users[0].id for e in events)
    admin_path = await register(client, hcps[0], rep)
    assert (await client.delete(admin_path + "/consent", headers=admin)).status_code == 204
    assert (await client.get(admin_path, headers=rep)).json()["status"] == "withdrawn"


async def test_voice_visit_requires_checkin_at_approval(voice, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "ENABLE_GPS_CHECKIN", True)
    monkeypatch.setattr(settings, "GPS_CHECKIN_REQUIRED_FOR_VISIT", True)
    client, _, _, hcps, auth, *_ = voice
    rep, other, admin, compliance = auth
    path = await register(client, hcps[0], rep)
    draft = (await process(client, path, rep)).json()
    edited = await review(client, path, rep, draft["revision"], {
        "subject": "Clinic", "interaction_type": "visit",
        "interaction_date": "2026-11-28T10:00:00Z",
    }, [])
    body = {"revision": edited.json()["revision"]}
    url = path + "/approve"
    assert (await client.post(url, headers=rep, json=body)).status_code == 422
    gps = {"visit_latitude": 0, "visit_longitude": 77, "visit_location_accuracy_m": 5}
    result = await client.post(url, headers=rep, json=body | gps)
    iid = result.json()["interaction_id"]
    url = f"interactions/{iid}"
    assert (await client.get(url, headers=other)).status_code == 404
    record = (await client.get(url, headers=compliance)).json()
    assert gps.items() <= record.items() and record["location_captured_at"]
    events = (await client.get("audit?action=INSERT", headers=admin)).json()
    changes = next(e["changes"] for e in events
                   if e["resource"] == "interactions" and e["record_id"] == iid)
    assert changes["gps_verified"] is True and not gps.keys() & changes.keys()
    patch = {"expected_updated_at": record["updated_at"], "interaction_type": "call"}
    call = (await client.patch(url, headers=rep, json=patch)).json()
    assert call["visit_latitude"] is None and call["location_captured_at"] is None
    patch = {"expected_updated_at": call["updated_at"], "interaction_type": "visit"}
    assert (await client.patch(url, headers=rep, json=patch)).status_code == 422


async def test_voice_new_atomic_and_concurrent_approval(voice):
    client, sessions, users, hcps, auth, transcribe, extract = voice
    rep, other, admin, compliance = auth
    path = await register(client, hcps[0], rep)
    response = await process(client, path, rep)
    assert response.status_code == 200, response.text
    draft = response.json()
    assert draft["status"] == "draft" and draft["transcript"] == TRANSCRIPT
    assert draft["baseline"]["interaction"] is None
    assert draft["proposal"]["commitments"][1]["explicit_date"] is None
    assert (await process(client, path, rep)).json() == draft
    transcribe.assert_awaited_once()
    extract.assert_awaited_once()
    async with sessions() as db:
        assert await db.scalar(select(func.count()).select_from(Interaction).where(Interaction.hcp_id == hcps[0].id)) == 0
    assert (await client.post(path + "/approve", headers=rep, json={"revision": draft["revision"]})).status_code == 422
    fields = {
        "subject": "Reviewed meeting", "interaction_type": "meeting", "notes": "Checked notes",
        "interaction_date": "2026-11-28T10:00:00Z",
        "meeting_summary": "Reviewed summary",
        "details": {"samples": [{"name": "Product A", "quantity": None}]},
    }
    bad_task = {"notes": "Send guide", "assigned_to": users[1].id, "due_date": DUE}
    duplicate = await review(client, path, rep, draft["revision"], {
        **fields, "notes": "REVIEWED   SUMMARY",
    }, [])
    assert duplicate.status_code == 422
    assert "Notes and meeting summary are the same" in duplicate.text
    edited = await review(client, path, rep, draft["revision"], fields, [bad_task])
    assert edited.status_code == 200, edited.text
    body = {"revision": edited.json()["revision"]}
    assert (await client.post(path + "/approve", headers=rep, json=body)).status_code == 403
    async with sessions() as db:
        assert await db.scalar(select(func.count()).select_from(Interaction).where(Interaction.hcp_id == hcps[0].id)) == 0
    edited = await review(client, path, rep, body["revision"], fields, [{**bad_task, "assigned_to": users[0].id}])
    assert edited.status_code == 200
    body = {"revision": edited.json()["revision"]}
    assert (await client.post(path + "/approve", headers=other, json=body)).status_code == 404
    assert (await client.post(path + "/approve", headers=compliance, json=body)).status_code == 404
    assert (await client.post(path + "/approve", headers=rep, json={"revision": body["revision"] - 1})).status_code == 409
    approved, replay = await asyncio.gather(*(
        client.post(path + "/approve", headers=rep, json=body) for _ in range(2)
    ))
    assert approved.status_code == replay.status_code == 200, (approved.text, replay.text)
    assert approved.json() == replay.json()
    assert len(approved.json()["followup_ids"]) == 1
    interaction = (await client.get("interactions/" + str(approved.json()["interaction_id"]), headers=rep)).json()
    assert interaction["meeting_summary"] == "Reviewed summary"
    assert interaction["notes"] == "Checked notes"
    assert datetime.fromisoformat(interaction["interaction_date"]) == datetime.fromisoformat(fields["interaction_date"])
    assert interaction["details"]["samples"] == [{"name": "Product A", "quantity": None}]
    assert not interaction["details"]["transcript"]
    assert (await client.get(path, headers=rep)).json()["transcript"] is None
    async with sessions() as db:
        assert await db.scalar(text("SELECT summary_available_at IS NULL FROM interactions WHERE id=:id"),
                               {"id": interaction["id"]})
        assert await db.scalar(select(func.count()).select_from(Interaction).where(Interaction.hcp_id == hcps[0].id)) == 1
    events = (await client.get("audit", headers=admin)).json()
    assert sum(e["action"] == "APPROVE" and e["record_id"] == draft["id"] and
               e["resource"] == "voice_drafts" for e in events) == 1
    assert TRANSCRIPT not in json.dumps(events)


async def test_whatsapp_detailed_context_uses_consented_voice(voice, monkeypatch):
    from app.api.middleware import rate_limit
    from app.modules.communication import drafting

    client, sessions, users, hcps, auth, _, _ = voice
    rep, _, admin, _ = auth
    monkeypatch.setattr(rate_limit, "engine", sessions.kw["bind"])
    monkeypatch.setattr(drafting.settings, "WHATSAPP_AI_ENABLED", True)
    monkeypatch.setattr(drafting.settings, "WHATSAPP_AI_USER_RPM", 20)
    monkeypatch.setattr(drafting.settings, "WHATSAPP_AI_GLOBAL_RPM", 20)
    generator = AsyncMock(return_value="Thank you for your time.")
    monkeypatch.setattr(drafting.client, "generate_text", generator)
    async with sessions.begin() as db:
        hcp = await db.get(HCP, hcps[0].id)
        hcp.phone = "+919876543210"

    registration = await client.post(ROOT, headers=rep, json={
        "hcp_id": hcps[0].id, "request_id": str(uuid4()),
        "consent_confirmed": True, "whatsapp_followup_consent": True,
    })
    assert registration.status_code == 201, registration.text
    draft_id = registration.json()["id"]
    path = f"{ROOT}/{draft_id}"
    processed = await process(client, path, rep)
    assert processed.status_code == 200
    edited = await review(client, path, rep, processed.json()["revision"], {
        "subject": "Reviewed meeting", "interaction_type": "meeting",
        "interaction_date": "2026-11-28T10:00:00Z",
        "meeting_summary": "Discussed brochure with the doctor",
        "notes": "Patient example identifier MRN1234",
    }, [])
    assert edited.status_code == 200, edited.text
    approved = await client.post(path + "/approve", headers=rep,
                                 json={"revision": edited.json()["revision"]})
    assert approved.status_code == 200, approved.text
    assert (await client.get(path, headers=rep)).json()["transcript"] is None

    url = f"http://test/api/v2/whatsapp/hcps/{hcps[0].id}/draft"
    response = await client.post(url, headers=rep, json={})
    assert response.status_code == 200, response.text
    assert not response.json()["voice_transcript_included"]
    assert TRANSCRIPT not in generator.await_args.args[0]
    assert "MRN1234" not in generator.await_args.args[0]

    response = await client.post(url, headers=rep, json={"detailed_context": True})
    assert response.status_code == 200, response.text
    assert response.json()["voice_transcript_included"]
    payload = json.loads(generator.await_args.args[0])
    assert payload["hcp_name"] == "Voice HCP"
    assert payload["summary"] == "Discussed brochure with the doctor"
    assert payload["notes"] == "Patient example identifier MRN1234"
    assert payload["voice_transcript"] == TRANSCRIPT
    assert generator.await_args.args[1] == drafting.DETAILED_PROMPT
    source_id = approved.json()["interaction_id"]
    assert response.json()["interaction_id"] == source_id
    assert "voice_transcript" in response.json()["context_fields"]
    sources = await client.get(url.replace("/draft", "/draft-sources"), headers=rep)
    assert sources.status_code == 200
    assert source_id in [row["id"] for row in sources.json()]
    assert (await client.post(url, headers=rep, json={"detailed_context": True, "interaction_id": 2147483647})).status_code == 404
    chosen = await client.post(url, headers=rep, json={"detailed_context": True, "interaction_id": source_id})
    assert chosen.status_code == 200 and chosen.json()["voice_transcript_included"]
    assert "987654" not in generator.await_args.args[0]
    audit = (await client.get("audit?action=READ", headers=admin)).json()
    assert any(event["record_id"] == approved.json()["interaction_id"]
               and event["changes"]["event"]["new"] == "whatsapp_ai_context_requested"
               for event in audit)
    assert "MRN1234" not in json.dumps(audit)

    response = await client.post(url, headers=admin, json={"detailed_context": True})
    assert response.status_code == 200, response.text
    assert not response.json()["voice_transcript_included"]
    async with sessions.begin() as db:
        stored = await db.get(VoiceDraft, draft_id)
        stored.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    response = await client.post(url, headers=rep, json={"detailed_context": True})
    assert response.status_code == 200, response.text
    assert not response.json()["voice_transcript_included"]
    async with sessions.begin() as db:
        await voice_service.expire_voice_drafts(db)
        stored = await db.get(VoiceDraft, draft_id)
        assert stored.status == "approved" and stored.transcript is None


async def test_voice_existing_proposal_preserves_fields_and_keeps_task_scope(voice):
    client, _, users, hcps, auth, _, _ = voice
    rep, _, admin, _ = auth
    record, task = await seed_existing(client, users[0], hcps[0], rep)
    foreign = await client.post("followups", headers=admin, json={
        "interaction_id": record["id"], "assigned_to": users[1].id, "notes": "Private task", "due_date": DUE,
    })
    assert foreign.status_code == 200
    path = await register(client, hcps[0], rep, record["id"])
    draft = (await process(client, path, rep)).json()
    assert draft["proposal"]["commitments"][0]["possible_task_ids"] == [task["id"]]
    assert draft["baseline"]["interaction"]["details"]["samples"][0]["quantity"] == 5
    assert [f["id"] for f in draft["baseline"]["followups"]] == [task["id"]]
    assert (await client.get(f"interactions/{record['id']}", headers=rep)).json() == record
    fields = {"details": {"outcomes": "Guide already sent"}}

    async def attempt(changes, revision, expected):
        edited = await review(client, path, rep, revision, fields, changes)
        assert edited.status_code == 200, edited.text
        revision = edited.json()["revision"]
        result = await client.post(path + "/approve", headers=rep, json={"revision": revision})
        assert result.status_code == expected, result.text
        return revision, result

    revision, _ = await attempt([{"id": foreign.json()["id"], "notes": "Change"}], draft["revision"], 404)
    revision, _ = await attempt([{"id": task["id"], "assigned_to": users[1].id}], revision, 403)
    revision, _ = await attempt([{"notes": "Send  the product guide", "assigned_to": users[0].id, "due_date": DUE}], revision, 409)
    updated_due = "2030-12-11T10:00:00Z"
    _, result = await attempt([{"id": task["id"], "status": "completed", "due_date": updated_due}], revision, 200)
    assert result.json() == {"interaction_id": record["id"], "followup_ids": [task["id"]]}
    current = (await client.get(f"interactions/{record['id']}", headers=rep)).json()
    assert current["notes"] == record["notes"] and current["subject"] == record["subject"]
    assert current["details"]["samples"] == record["details"]["samples"]
    assert current["details"]["sentiment"] == "neutral"
    assert current["details"]["outcomes"] == "Guide already sent"
    current_task = (await client.get(f"followups/{task['id']}", headers=rep)).json()
    assert current_task["status"] == "completed" and current_task["due_date"].startswith("2030-12-11")


@pytest.mark.parametrize("conflict", ["interaction", "task", "task_reassign", "reassign", "expire", "reject", "permission"])
async def test_voice_stale_or_closed_drafts_cannot_write(voice, conflict):
    client, sessions, users, hcps, auth, _, _ = voice
    rep, _, admin, _ = auth
    record, task = await seed_existing(client, users[0], hcps[0], rep)
    path = await register(client, hcps[0], rep, record["id"])
    draft = (await process(client, path, rep)).json()
    edited = await review(client, path, rep, draft["revision"], {"subject": "New draft subject"},
                          [{"id": task["id"], "status": "completed"}])
    assert edited.status_code == 200
    expected = 409
    if conflict == "interaction":
        assert (await client.patch(f"interactions/{record['id']}", headers=rep, json={
            "subject": "Concurrent edit", "expected_updated_at": record["updated_at"],
        })).status_code == 200
    elif conflict == "task":
        assert (await client.patch(f"followups/{task['id']}", headers=rep, json={
            "status": "in_progress",
        })).status_code == 200
    elif conflict == "task_reassign":
        assert (await client.patch(f"followups/{task['id']}", headers=admin, json={
            "assigned_to": users[1].id,
        })).status_code == 200
        visible = await client.get(path, headers=rep)
        assert visible.status_code == 200
        assert visible.json()["baseline"]["followups"] == []
        assert visible.json()["proposal"]["commitments"][0]["possible_task_ids"] == []
        assert visible.json()["review"] is None
        expected = 404
    elif conflict == "reassign":
        assert (await client.patch(f"hcps/{hcps[0].id}/assignment", headers=admin, json={
            "assigned_to": users[1].id,
        })).status_code == 200
        expected = 404
    elif conflict == "expire":
        async with sessions.begin() as db:
            stored = await db.get(VoiceDraft, draft["id"])
            stored.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
            await db.flush()
            assert await voice_service.expire_voice_drafts(db) == 1
        expected = 410
    elif conflict == "permission":
        async with sessions.begin() as db:
            (await db.get(Users, users[0].id)).role = "compliance_officer"
        expected = 403
    else:
        assert (await client.post(path + "/reject", headers=rep)).status_code == 204
    failed = await client.post(path + "/approve", headers=rep, json={"revision": edited.json()["revision"]})
    assert failed.status_code == expected, failed.text
    async with sessions() as db:
        assert (await db.get(Interaction, record["id"])).subject != "New draft subject"
        if conflict in ("expire", "reject"):
            stored = await db.get(VoiceDraft, draft["id"])
            assert stored.transcript is None and stored.review is None and stored.proposal is None


@pytest.mark.parametrize(("response", "status"), [
    (LLMConfigurationError("missing"), 503), (TranscriptionError("unavailable"), 502),
    (" ", 422), ("x" * 64001, 422),
], ids=["configuration", "provider", "empty", "length"])
async def test_voice_provider_errors_allow_safe_retry(voice, response, status):
    client, _, _, hcps, auth, transcribe, extract = voice
    rep = auth[0]
    path = await register(client, hcps[0], rep)
    if isinstance(response, Exception):
        transcribe.side_effect = response
    else:
        transcribe.return_value = response
    failed = await process(client, path, rep)
    assert failed.status_code == status, failed.text
    assert (await client.get(path, headers=rep)).json()["status"] == "failed"
    extract.assert_not_awaited()
    transcribe.side_effect = None
    transcribe.return_value = TRANSCRIPT
    extract.side_effect = LLMProviderError("test unavailable")
    assert (await process(client, path, rep)).status_code == 502
    extract.side_effect = None
    assert (await process(client, path, rep)).json()["status"] == "draft"


async def test_withdrawal_during_whisper_prevents_extraction(voice):
    client, _, _, hcps, auth, transcribe, extract = voice
    rep = auth[0]
    path = await register(client, hcps[0], rep)
    entered, resume = asyncio.Event(), asyncio.Event()

    async def whisper(*args):
        entered.set()
        await resume.wait()
        return TRANSCRIPT

    transcribe.side_effect = whisper
    pending = asyncio.create_task(process(client, path, rep))
    try:
        await asyncio.wait_for(entered.wait(), 5)
        assert (await client.delete(path + "/consent", headers=rep)).status_code == 204
    finally:
        resume.set()
    assert (await pending).status_code == 409
    extract.assert_not_awaited()
    assert (await client.get(path, headers=rep)).json()["status"] == "withdrawn"

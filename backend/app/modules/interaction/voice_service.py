"""Consent, review, and atomic persistence for voice interactions."""

import asyncio
import re
from datetime import datetime, timedelta, timezone
from hashlib import sha256

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.hcp_agent.voice import ExtractionError, run_voice_extraction
from app.core.authorization import Permission, field_rep_id, has_permission
from app.integrations.groq import LLMConfigurationError
from app.integrations.llm import LLMProviderError
from app.integrations.transcription import InvalidTranscript, TranscriptionError, transcribe, validate_transcript
from app.modules.auth.models import Users
from app.modules.auth.repository import UserRepository
from app.modules.followup.models import FollowUp
from app.modules.followup.schemas import FollowUpResponse
from app.modules.hcp.repository import HCPRepository
from app.modules.interaction.models import Interaction, VoiceDraft
from app.modules.interaction.repository import InteractionRepository
from app.modules.interaction.location import (
    LOCATION_FIELDS, VisitLocation, visit_location,
)
from app.modules.interaction.schemas import InteractionResponse
from app.modules.interaction.voice_repository import OPEN_STATUSES, VoiceRepository
from app.modules.interaction.voice_schemas import (
    ConsentRegistration, Extraction, VoiceApproval, VoiceDraftResponse, VoiceDraftSummary, VoiceReview,
    CRM_VOICE_SCOPE, WHATSAPP_VOICE_SCOPE,
)

PURPOSE = "hcp_meeting_documentation"
CONSENT_SCOPE = CRM_VOICE_SCOPE
RETENTION = timedelta(hours=24)
PROCESSING_LEASE = timedelta(minutes=2)
MAX_ATTEMPTS = 3


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _purge(draft: VoiceDraft):
    draft.transcript = draft.proposal = draft.baseline = draft.review = None
    draft.recording_hash = draft.lease_until = None


async def expire_voice_drafts(db: AsyncSession) -> int:
    repository = VoiceRepository(db)
    rows = await repository.expired(utcnow())
    for row in rows:
        if row.status == "approved":
            row.transcript = None
            await repository.audit(row, "EXPIRE", None, transcript_only=True)
            continue
        _purge(row)
        row.status = "expired"
        row.revision += 1
        await repository.audit(row, "EXPIRE", None)
    return len(rows)


def _require(user: Users, *permissions: Permission):
    if not all(has_permission(user.role, permission) for permission in permissions):
        raise HTTPException(403, "You do not have permission for this voice action")


def _normalized(value: str) -> str:
    return " ".join(value.lower().split())


def _require_distinct_notes(fields: dict, interaction: Interaction | None) -> None:
    if not {"notes", "meeting_summary"} & fields.keys():
        return
    notes = _normalized(fields.get("notes", getattr(interaction, "notes", None)) or "")
    summary = _normalized(fields.get("meeting_summary", getattr(interaction, "meeting_summary", None)) or "")
    if notes and notes == summary:
        raise HTTPException(422, "Notes and meeting summary are the same. Keep only the summary or enter distinct notes.")


def _match_followups(proposal: Extraction, tasks: list[dict]):
    def terms(value):
        return set(re.findall(r"\w{3,}", value.casefold())) - {
            "the", "and", "for", "with", "was", "will", "this", "that", "have", "from",
        }

    for commitment in proposal.commitments:
        keywords = terms(commitment.notes)
        matches = []
        for task in tasks:
            if not task["notes"]:
                continue
            task_terms = terms(task["notes"])
            shared = keywords & task_terms
            exact = _normalized(commitment.notes) == _normalized(task["notes"])
            if exact or len(shared) >= 2:
                matches.append((int(exact), len(shared) / len(keywords | task_terms), task["id"]))
        commitment.possible_task_ids = [match[2] for match in sorted(matches, reverse=True)[:5]]


class VoiceService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.repository = VoiceRepository(db)
        self.interactions = InteractionRepository(db)
        self.hcps = HCPRepository(db)

    async def _scope(self, user: Users, hcp_id: int, target_id: int | None, *, lock: bool = False):
        _require(user, Permission.HCP_READ, Permission.INTERACTION_READ,
                 Permission.INTERACTION_UPDATE if target_id else Permission.INTERACTION_CREATE)
        owner = field_rep_id(user)
        if await self.hcps.get_by_id(hcp_id, assigned_to=owner, for_update=lock) is None:
            raise HTTPException(404, "HCP not found")
        if target_id is not None:
            interaction = await self.interactions.get_by_id(target_id, user_id=owner, for_update=lock)
            if interaction is None or interaction.hcp_id != hcp_id:
                raise HTTPException(404, "Interaction not found")
            return interaction
        return None

    async def _owned(self, draft_id: int, owner_id: int, *, lock: bool = False) -> VoiceDraft:
        row = await self.repository.get(draft_id, owner_id, lock=lock)
        if row is None:
            raise HTTPException(404, "Voice draft not found")
        return row

    async def register(self, user: Users, data: ConsentRegistration):
        await self._scope(user, data.hcp_id, data.interaction_id, lock=True)
        now = utcnow()
        scope = WHATSAPP_VOICE_SCOPE if data.whatsapp_followup_consent else CONSENT_SCOPE
        draft, created = await self.repository.create(
            request_id=data.request_id, owner_id=user.id, hcp_id=data.hcp_id, target_id=data.interaction_id,
            purpose=PURPOSE, consent_scope=scope, consented_at=now, expires_at=now + RETENTION,
            status="consented",
        )
        if draft is None or (draft.owner_id, draft.hcp_id, draft.target_id, draft.consent_scope) != (user.id, data.hcp_id, data.interaction_id, scope):
            raise HTTPException(409, "Consent request identifier has already been used")
        if created:
            await self.repository.audit(draft, "CONSENT", user.id, purpose=PURPOSE, scope=scope)
        await self.db.commit()
        return await self._view_for(draft, user)

    @staticmethod
    def _view(draft: VoiceDraft) -> VoiceDraftResponse:
        result = VoiceDraftResponse.model_validate(draft)
        if draft.status == "approved":
            return result.model_copy(update={"transcript": None})
        if draft.status in OPEN_STATUSES and draft.expires_at <= utcnow():
            return result.model_copy(update={
                "status": "expired", "transcript": None, "proposal": None, "baseline": None, "review": None,
            })
        return result

    async def _view_for(self, draft: VoiceDraft, user: Users) -> VoiceDraftResponse:
        result = self._view(draft)
        if result.baseline is None or result.target_id is None:
            return result
        tasks = result.baseline["followups"]
        ids = {task["id"] for task in tasks}
        allowed = set()
        if has_permission(user.role, Permission.FOLLOWUP_READ):
            allowed = await self.repository.visible_followups(result.target_id, ids, field_rep_id(user))
        if ids == allowed:
            return result
        result.baseline = {**result.baseline, "followups": [task for task in tasks if task["id"] in allowed]}
        for commitment in result.proposal.commitments:
            commitment.possible_task_ids = [task_id for task_id in commitment.possible_task_ids if task_id in allowed]
        if result.review and any(task.id in ids - allowed for task in result.review.followups):
            result.review = None
        return result

    async def get(self, user: Users, draft_id: int):
        draft = await self._owned(draft_id, user.id)
        await self._scope(user, draft.hcp_id, draft.target_id)
        return await self._view_for(draft, user)

    async def list(self, user: Users, hcp_id: int, target_id: int | None, before: int | None):
        await self._scope(user, hcp_id, target_id)
        results = []
        for row in await self.repository.list(user.id, hcp_id, target_id, before):
            summary = VoiceDraftSummary.model_validate(row)
            if row.status in OPEN_STATUSES and row.expires_at <= utcnow():
                summary.status = "expired"
            results.append(summary)
        return results

    @staticmethod
    def _active(draft: VoiceDraft):
        if draft.withdrawn_at or draft.purpose != PURPOSE or draft.consent_scope not in (CONSENT_SCOPE, WHATSAPP_VOICE_SCOPE):
            raise HTTPException(409, "Active consent is required")
        if draft.expires_at <= utcnow():
            raise HTTPException(410, "Voice draft expired. Register new consent to continue.")

    async def _baseline(self, record: Interaction | None, user: Users) -> dict:
        if record is None:
            return {"interaction": None, "followups": [], "followups_truncated": False}
        values = InteractionResponse.model_validate(record).model_dump(
            mode="json", exclude=LOCATION_FIELDS,
        )
        # Draft snapshots never duplicate a legacy transcript.
        if values["details"]:
            values["details"].pop("transcript", None)
            values["details"].pop("voice_consent", None)
        tasks = []
        if has_permission(user.role, Permission.FOLLOWUP_READ):
            tasks = await self.repository.followups(record.id, field_rep_id(user))
        return {
            "interaction": values,
            "followups": [FollowUpResponse.model_validate(task).model_dump(mode="json") for task in tasks[:50]],
            "followups_truncated": len(tasks) > 50,
        }

    async def _processing_draft(
        self, draft_id: int, owner_id: int, family: str | None, attempt: int,
    ) -> tuple[VoiceDraft, Users]:
        draft = await self._owned(draft_id, owner_id, lock=True)
        self._active(draft)
        if draft.status != "processing" or draft.attempts != attempt or draft.lease_until <= utcnow():
            raise HTTPException(409, "Processing was superseded. Reload the draft.")
        user = await self.db.get(Users, owner_id, populate_existing=True)
        if not user or not user.is_active or not family or not await UserRepository(self.db).has_active_session(
            owner_id, family,
        ):
            raise HTTPException(401, "Session is no longer active")
        await self._scope(user, draft.hcp_id, draft.target_id)
        return draft, user

    async def process(self, user: Users, family: str | None, draft_id: int, content: bytes, mime: str):
        owner_id = user.id
        draft = await self._owned(draft_id, owner_id, lock=True)
        self._active(draft)
        await self._scope(user, draft.hcp_id, draft.target_id)
        now = utcnow()
        digest = sha256(content).hexdigest()
        if draft.recording_hash and draft.recording_hash != digest:
            raise HTTPException(409, "This consent is linked to another recording. Start a new voice draft.")
        if draft.status == "draft":
            return await self._view_for(draft, user)
        if draft.status == "processing" and draft.lease_until > now:
            raise HTTPException(409, "This recording is already processing. Reload the draft.")
        if draft.status not in ("consented", "failed", "processing") or draft.attempts >= MAX_ATTEMPTS:
            raise HTTPException(409, "This draft cannot process again. Start a new voice draft.")
        draft.status = "processing"
        draft.lease_until = now + PROCESSING_LEASE
        draft.recording_hash = digest
        draft.attempts += 1
        draft.revision += 1
        attempt = draft.attempts
        await self.repository.audit(draft, "PROCESS", owner_id, attempt=attempt)
        await self.db.commit()

        try:
            async with asyncio.timeout(95):
                transcript = validate_transcript(await transcribe(content, mime))
                await self._processing_draft(draft_id, owner_id, family, attempt)
                await self.db.rollback()
                proposal = await run_voice_extraction(transcript)
                draft, current = await self._processing_draft(draft_id, owner_id, family, attempt)
                record = await self._scope(current, draft.hcp_id, draft.target_id, lock=True)
                baseline = await self._baseline(record, current)
                _match_followups(proposal, baseline["followups"])
                draft.baseline = baseline
                draft.transcript = transcript
                draft.proposal = proposal.model_dump(mode="json")
                draft.lease_until = None
                draft.status = "draft"
                draft.revision += 1
                await self.repository.audit(draft, "READY", owner_id)
            await self.db.commit()
            return await self._view_for(draft, current)
        except (LLMConfigurationError, TranscriptionError, LLMProviderError, ExtractionError,
                InvalidTranscript, TimeoutError, HTTPException) as error:
            await self.db.rollback()
            failed = await self.repository.get(draft_id, owner_id, lock=True)
            if failed and failed.status == "processing" and failed.attempts == attempt:
                failed.status = "failed"
                failed.lease_until = None
                failed.revision += 1
                await self.repository.audit(failed, "FAILED", owner_id)
                await self.db.commit()
            if isinstance(error, HTTPException):
                raise
            if isinstance(error, LLMConfigurationError):
                raise HTTPException(503, "Voice provider is not configured") from None
            if isinstance(error, (ExtractionError, TranscriptionError, LLMProviderError, TimeoutError)):
                raise HTTPException(502, "Voice provider could not complete processing. Try again.") from None
            raise HTTPException(422, str(error)) from None

    @staticmethod
    def _reviewable(draft: VoiceDraft, revision: int):
        VoiceService._active(draft)
        if draft.status != "draft" or draft.revision != revision:
            raise HTTPException(409, "Draft changed or is no longer editable. Reload it before continuing.")

    async def save_review(self, user: Users, draft_id: int, review: VoiceReview):
        draft = await self._owned(draft_id, user.id, lock=True)
        interaction = await self._scope(user, draft.hcp_id, draft.target_id)
        self._reviewable(draft, review.revision)
        _require_distinct_notes(review.interaction.model_dump(exclude_unset=True), interaction)
        draft.revision += 1
        draft.review = review.model_copy(update={"revision": draft.revision}).model_dump(mode="json", exclude_unset=True)
        await self.repository.audit(draft, "REVIEW", user.id)
        await self.db.commit()
        return await self._view_for(draft, user)

    async def close(self, user: Users, draft_id: int, *, withdraw: bool):
        # An owner can revoke consent even after reassignment or a role change.
        # Admins may action an HCP privacy request without reading draft content.
        owner_id = None if withdraw and user.role == "admin" else user.id
        draft = await self.repository.get(draft_id, owner_id, lock=True)
        if draft is None:
            raise HTTPException(404, "Voice draft not found")
        if withdraw and draft.withdrawn_at is None:
            draft.withdrawn_at = utcnow()
            draft.status = "withdrawn"
            action = "WITHDRAW"
        elif not withdraw and draft.status in OPEN_STATUSES:
            draft.status = "rejected"
            action = "REJECT"
        else:
            if not withdraw and draft.status != "rejected":
                raise HTTPException(409, "This draft cannot be rejected")
            return
        _purge(draft)
        draft.revision += 1
        await self.repository.audit(draft, action, user.id)
        await self.db.commit()

    async def approve(
        self, user: Users, draft_id: int, revision: int, location: VisitLocation,
    ) -> VoiceApproval:
        draft = await self._owned(draft_id, user.id, lock=True)
        interaction = await self._scope(user, draft.hcp_id, draft.target_id, lock=True)
        if draft.status == "approved":
            if draft.revision != revision:
                raise HTTPException(409, "This revision was not approved")
            return VoiceApproval.model_validate(draft.result)
        self._reviewable(draft, revision)
        if draft.review is None:
            raise HTTPException(422, "Save the reviewed changes before approving")
        try:
            review = VoiceReview.model_validate(draft.review)
        except ValidationError:
            raise HTTPException(422, "Review the draft again before approving") from None
        fields = review.interaction.model_dump(exclude_unset=True, exclude={"details"})
        details = review.interaction.details
        if not fields and details is None and not review.followups:
            raise HTTPException(422, "Select at least one change to approve")
        if interaction is not None:
            old_version = datetime.fromisoformat(draft.baseline["interaction"]["updated_at"])
            if interaction.updated_at != old_version:
                raise HTTPException(409, "Interaction changed. Create a fresh draft before applying updates.")
        elif not all(fields.get(field) for field in ("subject", "interaction_type", "interaction_date")):
            raise HTTPException(422, "Confirm the subject, interaction type and meeting date")

        _require_distinct_notes(fields, interaction)
        kind = fields.get("interaction_type")
        if kind is None:
            kind = interaction.interaction_type
        fields.update(visit_location(kind, location, interaction))
        await self.db.execute(text("SELECT set_config('crm.source', 'voice_review', true)"))
        if interaction is None:
            interaction = Interaction(hcp_id=draft.hcp_id, user_id=user.id)
            self.db.add(interaction)
        for field, value in fields.items():
            if field == "meeting_summary" and value == "":
                value = None
            setattr(interaction, field, value)
        changed_details = details.model_dump(mode="json", exclude_unset=True) if details is not None else {}
        if changed_details:
            interaction.details = {**(interaction.details or {}), **changed_details}
        if draft.target_id is not None and (fields or changed_details):
            interaction.updated_at = utcnow()
        await self.db.flush()
        tasks = await self._apply_followups(user, interaction, draft, review.followups)
        await self.db.flush()
        result = VoiceApproval(interaction_id=interaction.id, followup_ids=[task.id for task in tasks])
        draft.result = result.model_dump(mode="json")
        draft.status = "approved"
        draft.approved_at = utcnow()
        draft.approved_by = user.id
        followup_transcript = draft.transcript if draft.consent_scope == WHATSAPP_VOICE_SCOPE else None
        _purge(draft)
        draft.transcript = followup_transcript
        await self.repository.audit(
            draft, "APPROVE", user.id, interaction_id=interaction.id, followup_ids=result.followup_ids,
            fields=sorted(fields), detail_fields=sorted(changed_details),
        )
        await self.db.commit()
        return result

    async def _apply_followups(self, user: Users, interaction: Interaction, draft: VoiceDraft, changes):
        owner = field_rep_id(user)
        baseline = {task["id"]: task for task in draft.baseline["followups"]}
        seen_tasks = set()
        seen_notes = set()
        tasks = []
        for change in sorted(changes, key=lambda item: (item.id is None, item.id or 0)):
            fields = change.model_dump(exclude_unset=True, exclude={"id"})
            if change.id is not None:
                _require(user, Permission.FOLLOWUP_READ, Permission.FOLLOWUP_UPDATE)
                if change.id in seen_tasks:
                    raise HTTPException(422, "An existing follow-up can only be edited once per draft")
                seen_tasks.add(change.id)
                query = select(FollowUp).where(FollowUp.id == change.id, FollowUp.interaction_id == interaction.id)
                if owner is not None:
                    query = query.where(FollowUp.assigned_to == owner)
                task = await self.db.scalar(query.with_for_update().execution_options(populate_existing=True))
                if task is None or task.id not in baseline:
                    raise HTTPException(404, "Follow-up is outside this draft")
                if task.updated_at != datetime.fromisoformat(baseline[task.id]["updated_at"]):
                    raise HTTPException(409, "Follow-up changed. Create a fresh draft before applying updates.")
            else:
                _require(user, Permission.FOLLOWUP_READ, Permission.FOLLOWUP_CREATE)
                normalized = _normalized(change.notes)
                if normalized in seen_notes or await self.repository.matching_notes(interaction.id, normalized, owner):
                    raise HTTPException(409, "A matching follow-up already exists. Review the existing task.")
                seen_notes.add(normalized)
                task = FollowUp(interaction_id=interaction.id, status="pending")
            if "assigned_to" in fields:
                if owner is not None and fields["assigned_to"] != owner:
                    raise HTTPException(403, "Field representatives can only assign follow-ups to themselves")
                assignee = await self.db.get(Users, fields["assigned_to"], populate_existing=True)
                if not assignee or not assignee.is_active or not has_permission(assignee.role, Permission.FOLLOWUP_UPDATE):
                    raise HTTPException(422, "Select an active CRM user")
            for field, value in fields.items():
                setattr(task, field, value)
            if change.id is None:
                self.db.add(task)
            tasks.append(task)
        return tasks

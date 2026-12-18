import json
from datetime import datetime

from sqlalchemy import and_, or_, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.modules.followup.models import FollowUp
from app.modules.interaction.models import VoiceDraft

OPEN_STATUSES = ("consented", "processing", "draft", "failed")


class VoiceRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def create(self, **fields) -> tuple[VoiceDraft | None, bool]:
        result = await self.db.scalar(
            insert(VoiceDraft).values(**fields)
            .on_conflict_do_nothing(index_elements=[VoiceDraft.request_id])
            .returning(VoiceDraft)
        )
        if result is not None:
            return result, True
        existing = await self.db.scalar(
            select(VoiceDraft).where(VoiceDraft.request_id == fields["request_id"])
        )
        return existing, False

    async def get(self, draft_id: int, owner_id: int | None, *, lock: bool = False) -> VoiceDraft | None:
        query = select(VoiceDraft).where(VoiceDraft.id == draft_id)
        if owner_id is not None:
            query = query.where(VoiceDraft.owner_id == owner_id)
        if lock:
            query = query.with_for_update().execution_options(populate_existing=True)
        return await self.db.scalar(query)

    async def list(self, owner_id: int, hcp_id: int, target_id: int | None, before: int | None):
        query = (
            select(VoiceDraft).options(load_only(
                VoiceDraft.hcp_id, VoiceDraft.target_id, VoiceDraft.owner_id, VoiceDraft.purpose,
                VoiceDraft.consent_scope, VoiceDraft.status, VoiceDraft.consented_at, VoiceDraft.withdrawn_at,
                VoiceDraft.expires_at, VoiceDraft.approved_at, VoiceDraft.approved_by, VoiceDraft.revision,
                VoiceDraft.result,
            )).where(
                VoiceDraft.owner_id == owner_id, VoiceDraft.hcp_id == hcp_id,
                VoiceDraft.target_id == target_id,
            ).order_by(VoiceDraft.id.desc()).limit(20)
        )
        if before is not None:
            query = query.where(VoiceDraft.id < before)
        return (await self.db.scalars(query)).all()

    async def followups(self, interaction_id: int, assignee: int | None):
        query = select(FollowUp).where(FollowUp.interaction_id == interaction_id)
        if assignee is not None:
            query = query.where(FollowUp.assigned_to == assignee)
        return (await self.db.scalars(query.order_by(FollowUp.updated_at.desc(), FollowUp.id.desc()).limit(51))).all()

    async def visible_followups(self, interaction_id: int, ids: set[int], assignee: int | None) -> set[int]:
        if not ids:
            return set()
        query = select(FollowUp.id).where(FollowUp.interaction_id == interaction_id, FollowUp.id.in_(ids))
        if assignee is not None:
            query = query.where(FollowUp.assigned_to == assignee)
        return set((await self.db.scalars(query)).all())

    async def matching_notes(self, interaction_id: int, notes: str, assignee: int | None) -> bool:
        # The database check also covers tasks outside the limited review window.
        return bool(await self.db.scalar(text("""
            SELECT EXISTS (SELECT 1 FROM followups
            WHERE interaction_id=:interaction
              AND (CAST(:assignee AS integer) IS NULL OR assigned_to=:assignee)
              AND lower(btrim(regexp_replace(notes, '[[:space:]]+', ' ', 'g'))) = :notes
              AND status IN ('pending', 'in_progress'))
        """), {"interaction": interaction_id, "notes": notes, "assignee": assignee}))

    async def audit(self, draft: VoiceDraft, action: str, actor: int | None, **metadata):
        await self.db.execute(text("""
            INSERT INTO audit_events(actor_id, resource, record_id, action, changes, source)
            VALUES (:actor, 'voice_drafts', :draft, :action, CAST(:changes AS jsonb), 'voice_review')
        """), {
            "actor": actor, "draft": draft.id, "action": action,
            "changes": json.dumps({"hcp_id": draft.hcp_id, "target_id": draft.target_id, **metadata}),
        })

    async def expired(self, now: datetime):
        return (await self.db.scalars(
            select(VoiceDraft).where(
                VoiceDraft.expires_at <= now,
                or_(VoiceDraft.status.in_(OPEN_STATUSES),
                    and_(VoiceDraft.status == "approved", VoiceDraft.transcript.is_not(None))),
            )
            .order_by(VoiceDraft.expires_at, VoiceDraft.id).limit(50).with_for_update(skip_locked=True)
        )).all()

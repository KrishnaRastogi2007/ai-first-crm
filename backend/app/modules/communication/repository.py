"""Database queries for communication."""

from datetime import datetime, timedelta, timezone
from uuid import UUID

from app.modules.followup.models import FollowUp
from app.modules.communication.models import CommunicationActivity
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.audit.repository import audit_change
from app.modules.communication.models import WhatsAppTemplate
from app.modules.hcp.models import HCP
from app.modules.interaction.models import Interaction, VoiceDraft
from app.modules.interaction.repository import InteractionRepository
from app.modules.interaction.voice_schemas import WHATSAPP_VOICE_SCOPE


class WhatsAppRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def brochures(self):
        rows = await self.db.execute(text("""SELECT id,name,version,brochure_url FROM products
            WHERE status='approved' AND brochure_url LIKE 'https://%' ORDER BY name,id"""))
        return rows.mappings().all()

    async def brochure(self, product_id):
        rows = await self.db.execute(text("""SELECT id,name,version,brochure_url FROM products
            WHERE id=:id AND status='approved' AND brochure_url LIKE 'https://%' FOR SHARE"""),
            {"id": product_id})
        return rows.mappings().first()

    async def lock_activity(self, hcp_id, actor_id, activity_id):
        return await self.db.scalar(select(CommunicationActivity).where(
            CommunicationActivity.id == activity_id, CommunicationActivity.actor_id == actor_id,
            CommunicationActivity.hcp_id == hcp_id).with_for_update())

    async def record_sent(self, hcp_id, actor_id, activity_id, create_followup):
        now = datetime.now(timezone.utc)
        interaction = Interaction(hcp_id=hcp_id, user_id=actor_id, interaction_type="other", request_key=f"whatsapp:{activity_id}",
            subject="WhatsApp Message Sent", interaction_date=now)
        self.db.add(interaction)
        await self.db.flush()
        if create_followup:
            task = FollowUp(interaction_id=interaction.id, assigned_to=actor_id,
                due_date=now + timedelta(days=3), status="pending", notes="Follow up on WhatsApp message")
            self.db.add(task)


    async def list_templates(self, include_inactive):
        query = select(WhatsAppTemplate).where(WhatsAppTemplate.deleted_at.is_(None)).order_by(
            WhatsAppTemplate.name, WhatsAppTemplate.id
        )
        if not include_inactive:
            query = query.where(WhatsAppTemplate.active.is_(True))
        return (await self.db.scalars(query)).all()

    async def insert_template(self, params: dict):
        return await self.db.scalar(
            text("""INSERT INTO whatsapp_templates(name,body,active)
        VALUES (:name,:body,:active) RETURNING id"""),
            params,
        )

    async def update_template(self, params: dict):
        return await self.db.scalar(
            text("""UPDATE whatsapp_templates SET name=:name,body=:body,
        active=:active,version=version+1 WHERE id=:key AND version=:version
        AND deleted_at IS NULL RETURNING version"""),
            params,
        )

    async def delete_template(self, key, version):
        return await self.db.scalar(
            text("""UPDATE whatsapp_templates SET active=false,deleted_at=now(),version=version+1
            WHERE id=:key AND version=:version AND deleted_at IS NULL RETURNING id"""),
            {"key": key, "version": version},
        )

    async def get_chat_context(self, params: dict):
        result = await self.db.execute(
            text("""SELECT h.id AS hcp_id,t.id,t.body,t.version,h.name AS hcp_name,h.phone,h.assigned_to,
        h.organization AS hcp_organization,
        COALESCE((SELECT string_agg(s.name, ', ' ORDER BY s.name)
                  FROM hcp_specializations hs JOIN specializations s ON s.id=hs.specialization_id
                  WHERE hs.hcp_id=h.id), h.specialty) AS hcp_specializations,
        (SELECT name FROM users WHERE id=h.assigned_to) AS assigned_rep_name
        FROM hcps h CROSS JOIN whatsapp_templates t WHERE h.id=:hcp AND t.id=:template
        AND t.active AND t.deleted_at IS NULL
        AND (:all_hcps OR h.assigned_to=:actor) FOR SHARE OF h,t"""),
            params,
        )
        return result.mappings().first()

    async def get_base_context(self, actor_id, hcp_id, all_hcps):
        result = await self.db.execute(text("""SELECT h.id AS hcp_id,h.name AS hcp_name,h.phone,h.assigned_to,
            h.organization AS hcp_organization,
            COALESCE((SELECT string_agg(s.name, ', ' ORDER BY s.name)
                FROM hcp_specializations hs JOIN specializations s ON s.id=hs.specialization_id
                WHERE hs.hcp_id=h.id), h.specialty) AS hcp_specializations,
            (SELECT name FROM users WHERE id=h.assigned_to) AS assigned_rep_name
            FROM hcps h WHERE h.id=:hcp AND (:all_hcps OR h.assigned_to=:actor) FOR SHARE OF h"""),
            {"hcp": hcp_id, "actor": actor_id, "all_hcps": all_hcps})
        return result.mappings().first()

    async def lock_batch(self, batch_id: UUID):
        # Serialize creation of the same batch across workers.
        await self.db.execute(text("SELECT pg_advisory_xact_lock(:key)"),
                              {"key": int.from_bytes(batch_id.bytes[:8], 'big', signed=True)})

    async def batch_activities(self, batch_id):
        return (await self.db.scalars(select(CommunicationActivity).where(
            CommunicationActivity.batch_id == batch_id).order_by(CommunicationActivity.id))).all()

    def dispatch_session(self):
        return async_sessionmaker(self.db.bind, expire_on_commit=False)()

    async def create_bulk_activity(self, **values):
        activity = CommunicationActivity(**values)
        self.db.add(activity)
        await self.db.flush()
        return activity

    async def lock_bulk_activities(self, batch_id, actor_id, activity_ids):
        return (await self.db.scalars(select(CommunicationActivity).where(
            CommunicationActivity.batch_id == batch_id, CommunicationActivity.actor_id == actor_id,
            CommunicationActivity.id.in_(activity_ids)).order_by(CommunicationActivity.id)
            .with_for_update().execution_options(populate_existing=True))).all()

    async def lock_dispatch(self, activity_id):
        return await self.db.scalar(select(CommunicationActivity).where(
            CommunicationActivity.id == activity_id).with_for_update().execution_options(populate_existing=True))

    async def lock_external(self, message_id, reference):
        filters = CommunicationActivity.external_message_id == message_id
        if reference:
            filters = filters | ((CommunicationActivity.request_id == reference) &
                                 CommunicationActivity.external_message_id.is_(None))
        return await self.db.scalar(select(CommunicationActivity).where(
            CommunicationActivity.provider_used == "meta_cloud", filters)
            .with_for_update().execution_options(populate_existing=True))

    async def get_recipient(self, actor_id: int, hcp_id: int, *, all_hcps: bool, lock: bool = False):
        statement = select(HCP.id, HCP.name, HCP.phone, HCP.assigned_to).where(HCP.id == hcp_id)
        if not all_hcps:
            statement = statement.where(HCP.assigned_to == actor_id)
        if lock:
            statement = statement.with_for_update(read=True, of=HCP)
        return (await self.db.execute(statement)).mappings().first()

    def interaction_scope(self, hcp_id: int, author_id: int | None):
        filters = [Interaction.hcp_id == hcp_id, Interaction.request_key.like("whatsapp:%").is_not(True)]
        if author_id is not None:
            filters.append(Interaction.user_id == author_id)
        return filters

    async def draft_sources(self, hcp_id: int, author_id: int | None):
        statement = select(Interaction.id, Interaction.subject, Interaction.interaction_date).where(
            *self.interaction_scope(hcp_id, author_id),
        ).order_by(Interaction.interaction_date.desc(), Interaction.id.desc()).limit(30)
        return (await self.db.execute(statement)).mappings().all()

    async def latest_interaction(self, hcp_id: int, author_id: int | None, interaction_id: int | None = None):
        statement = select(
            Interaction.id,
            Interaction.interaction_date,
            Interaction.notes,
            Interaction.meeting_summary,
            Interaction.discussed_products,
            Interaction.details["outcomes"].as_string().label("outcomes"),
        ).where(*self.interaction_scope(hcp_id, author_id))
        if interaction_id is not None:
            statement = statement.where(Interaction.id == interaction_id)
        statement = statement.order_by(Interaction.interaction_date.desc(), Interaction.id.desc()).limit(1)
        return (await self.db.execute(statement)).mappings().first()

    async def next_followup(self, hcp_id: int, owner_id: int | None):
        statement = select(FollowUp.due_date).join(Interaction, Interaction.id == FollowUp.interaction_id).where(
            Interaction.hcp_id == hcp_id,
            FollowUp.status.in_(("pending", "in_progress")),
            FollowUp.due_date >= func.now(),
        )
        if owner_id is not None:
            statement = statement.where(FollowUp.assigned_to == owner_id, Interaction.user_id == owner_id)
        return await self.db.scalar(statement.order_by(FollowUp.due_date, FollowUp.id).limit(1))

    async def consented_transcript(self, hcp_id: int, interaction_id: int, owner_id: int):
        statement = select(VoiceDraft.transcript).where(
            VoiceDraft.hcp_id == hcp_id,
            VoiceDraft.owner_id == owner_id,
            VoiceDraft.result["interaction_id"].as_integer() == interaction_id,
            VoiceDraft.status == "approved",
            VoiceDraft.consent_scope == WHATSAPP_VOICE_SCOPE,
            VoiceDraft.withdrawn_at.is_(None),
            VoiceDraft.expires_at > func.clock_timestamp(),
            VoiceDraft.transcript.is_not(None),
        ).order_by(VoiceDraft.approved_at.desc(), VoiceDraft.id.desc()).limit(1)
        return await self.db.scalar(statement)

    async def approved_product_names(self, product_ids: list[int]) -> list[str]:
        products = await InteractionRepository(self.db).approved_products(product_ids)
        return [products[product_id]["name"] for product_id in product_ids if product_id in products]

    async def list_activities(self, params: dict):
        result = await self.db.execute(
            text("""
            SELECT a.id, a.actor_id=:actor AS is_own, a.event, a.created_at, a.template_id, a.template_version, u.name AS actor_name, a.provider_used, a.batch_id
            FROM communication_activities a JOIN hcps h ON h.id=a.hcp_id LEFT JOIN users u ON u.id=a.actor_id
            WHERE h.id=:hcp AND (:all_hcps OR h.assigned_to=:actor)
            ORDER BY a.id DESC LIMIT 20
        """),
            params,
        )
        return result.mappings().all()

    async def find_existing_activity(self, params: dict):
        return await self.db.scalar(
            text("""SELECT id FROM communication_activities WHERE request_id=:request
        AND actor_id=:actor AND hcp_id=:hcp AND fingerprint=:fingerprint"""),
            params,
        )

    async def insert_activity(self, params: dict):
        return await self.db.scalar(
            text("""INSERT INTO communication_activities
        (actor_id,hcp_id,template_id,template_version,request_id,fingerprint)
        VALUES (:actor,:hcp,:template,:version,:request,:fingerprint)
        ON CONFLICT(request_id) DO NOTHING RETURNING id"""),
            params,
        )

    async def commit(self):
        await self.db.commit()

    async def audit_change(
        self, actor_id, resource, record_id, action, previous, current
    ):
        await audit_change(
            self.db, actor_id, resource, record_id, action, previous, current
        )

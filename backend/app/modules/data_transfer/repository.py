"""Database operations for bulk HCP import and report exports."""

from sqlalchemy import func, insert, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.modules.auth.models import Users
from app.modules.followup.models import FollowUp
from app.modules.hcp.models import HCP, HCPSpecialization, Specialization
from app.modules.interaction.models import Interaction


class DataTransferRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def lock_import(self):
        # Serialize imports and wait for concurrent HCP writes before duplicate checks.
        await self.db.execute(text("SET LOCAL lock_timeout = '5s'"))
        await self.db.execute(text("LOCK TABLE hcps IN SHARE ROW EXCLUSIVE MODE"))

    async def active_rep(self, user_id):
        return await self.db.scalar(
            select(Users.id)
            .where(
                Users.id == user_id,
                Users.is_active,
                Users.role == "field_representative",
            )
            .with_for_update(read=True)
        )

    async def catalog(self):
        return dict(
            (name.casefold(), spec_id)
            for name, spec_id in (
                await self.db.execute(select(Specialization.name, Specialization.id))
            ).all()
        )

    async def duplicate_contacts(self, emails, phones):
        compact = set()
        for phone in phones:
            compact.update((phone, "00" + phone[1:]))
            code = settings.HCP_DEFAULT_COUNTRY_CODE
            if phone.startswith(code):
                national = phone[len(code) :]
                compact.update((national, "0" + national))
        stmt = select(HCP.email, HCP.phone).where(
            or_(
                func.lower(func.btrim(HCP.email)).in_(emails),
                func.regexp_replace(HCP.phone, r"[\s()-]", "", "g").in_(compact),
            )
        )
        return (await self.db.execute(stmt)).all()

    async def insert_hcps(self, records, assigned_to):
        if not records:
            return
        await self.db.execute(
            text("SELECT set_config('crm.source', 'bulk_import', true)")
        )
        payloads = [
            record.model_dump(exclude={"specialization_ids"})
            | {"assigned_to": assigned_to}
            for record in records
        ]
        result = await self.db.execute(
            insert(HCP).returning(HCP.id, HCP.email), payloads
        )
        ids = {email: hcp_id for hcp_id, email in result.all()}
        links = [
            {"hcp_id": ids[record.email], "specialization_id": spec_id}
            for record in records
            for spec_id in set(record.specialization_ids)
        ]
        if links:
            await self.db.execute(insert(HCPSpecialization), links)
        await self.db.commit()

    async def report(self, report_type, start, end, owner_id=None):
        if report_type == "followups":
            statement = (
                select(
                    FollowUp.id,
                    FollowUp.interaction_id,
                    HCP.id.label("hcp_id"),
                    HCP.name.label("hcp_name"),
                    FollowUp.assigned_to,
                    Users.name.label("representative"),
                    FollowUp.due_date,
                    FollowUp.status,
                    FollowUp.notes,
                    FollowUp.created_at,
                    FollowUp.updated_at,
                )
                .select_from(FollowUp)
                .join(Interaction, Interaction.id == FollowUp.interaction_id)
                .join(HCP, HCP.id == Interaction.hcp_id)
                .join(Users, Users.id == FollowUp.assigned_to)
                .where(FollowUp.due_date >= start, FollowUp.due_date < end)
                .order_by(FollowUp.due_date, FollowUp.id)
            )
            if owner_id is not None:
                statement = statement.where(FollowUp.assigned_to == owner_id)
        else:
            statement = select(
                Interaction.id,
                HCP.id.label("hcp_id"),
                HCP.name.label("hcp_name"),
                Interaction.user_id,
                Users.name.label("representative"),
                Interaction.interaction_date,
            )
            if report_type == "samples":
                statement = statement.add_columns(
                    Interaction.details["samples"].label("samples")
                )
                statement = statement.where(
                    func.json_typeof(Interaction.details["samples"]) == "array"
                )
            else:
                statement = statement.add_columns(
                    Interaction.interaction_type,
                    Interaction.subject,
                    Interaction.notes,
                    Interaction.meeting_summary,
                    Interaction.discussed_products,
                    Interaction.details["sentiment"].as_string().label("sentiment"),
                    Interaction.details["outcomes"].as_string().label("outcomes"),
                )
            statement = (
                statement.select_from(Interaction)
                .join(HCP, HCP.id == Interaction.hcp_id)
                .join(Users, Users.id == Interaction.user_id)
                .where(
                    Interaction.interaction_date >= start,
                    Interaction.interaction_date < end,
                )
                .order_by(Interaction.interaction_date, Interaction.id)
            )
            if owner_id is not None:
                statement = statement.where(Interaction.user_id == owner_id)
        return await self.db.stream(statement.execution_options(yield_per=250))

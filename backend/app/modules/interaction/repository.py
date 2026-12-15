from sqlalchemy import select, func, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.interaction.models import Interaction
from app.modules.followup.models import FollowUp


class InteractionRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_all(self, limit: int, offset: int, user_id: int | None = None,
                      hcp_id: int | None = None, subject: str | None = None,
                      interaction_id: int | None = None, compliance_status: str | None = None):
        filters = [] if user_id is None else [Interaction.user_id == user_id]
        if hcp_id is not None:
            filters.append(Interaction.hcp_id == hcp_id)
        if interaction_id is not None:
            filters.append(Interaction.id == interaction_id)
        if compliance_status:
            filters.append(text("""
                COALESCE((SELECT status FROM interaction_reviews WHERE interaction_id=interactions.id),
                         'pending_review') = :compliance_status
            """).bindparams(compliance_status=compliance_status))
        if subject:
            filters.append(Interaction.subject.icontains(subject, autoescape=True))
        result = await self.db.execute(
            select(Interaction)
            .where(*filters)
            .order_by(Interaction.id)
            .offset(offset)
            .limit(limit)
        )

        items = result.scalars().all()
        count_result = await self.db.execute(
            select(func.count()).select_from(Interaction).where(*filters)
        )
        total = count_result.scalar_one()

        return items,total

    async def approved_products(self, ids: list[int]) -> dict[int, dict]:
        rows = await self.db.execute(text("""
            SELECT id, name FROM products
            WHERE id = ANY(CAST(:ids AS integer[])) AND status = 'approved'
            ORDER BY id FOR SHARE
        """), {"ids": ids})
        return {row.id: {"id": row.id, "name": row.name} for row in rows}

    async def get_by_id(
        self, interaction_id: int, user_id: int | None = None, *, for_update: bool = False
    ):
        query = select(Interaction).where(Interaction.id == interaction_id)
        if user_id is not None:
            query = query.where(Interaction.user_id == user_id)
        if for_update:
            query = query.with_for_update().execution_options(populate_existing=True)
        result = await self.db.execute(query)

        return result.scalar_one_or_none()

    async def create(self, interaction: Interaction):
        self.db.add(interaction)

        await self.db.commit()

        await self.db.refresh(interaction)

        return interaction

    async def create_with_followups(self, interaction, actions):
        self.db.add(interaction)
        await self.db.flush()
        self.db.add_all([
            FollowUp(interaction_id=interaction.id, assigned_to=interaction.user_id,
                     status="pending", notes=action.notes, due_date=action.due_date)
            for action in actions
        ])
        await self.db.commit()
        await self.db.refresh(interaction)
        return interaction

    async def lock_request(self, key: str):
        lock_id = int.from_bytes(bytes.fromhex(key[:16]), "big", signed=True)
        await self.db.execute(select(func.pg_advisory_xact_lock(lock_id)))
        return await self.db.scalar(select(Interaction).where(Interaction.request_key == key))

    async def update(self, interaction: Interaction):
        await self.db.commit()

        await self.db.refresh(interaction)

        return interaction

    async def delete(self, interaction: Interaction):
        await self.db.delete(interaction)

        await self.db.commit()

        return True

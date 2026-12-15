from sqlalchemy import select,func
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.followup.models import FollowUp


class FollowUpRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_all(self, limit: int, offset: int, assigned_to: int | None = None, status: str | None = None):
        filters = [] if assigned_to is None else [FollowUp.assigned_to == assigned_to]
        if status:
            filters.append(FollowUp.status == status)
        result = await self.db.execute(
            select(FollowUp)
            .where(*filters)
            .order_by(FollowUp.id)
            .offset(offset)
            .limit(limit)
        )

        items = result.scalars().all()
        count_result = await self.db.execute(
            select(func.count()).select_from(FollowUp).where(*filters)
        )
        total=count_result.scalar_one()
        return items,total

    async def get_by_id(
        self, followup_id: int, assigned_to: int | None = None, *, for_update: bool = False
    ):
        query = select(FollowUp).where(FollowUp.id == followup_id)
        if assigned_to is not None:
            query = query.where(FollowUp.assigned_to == assigned_to)
        if for_update:
            query = query.with_for_update().execution_options(populate_existing=True)
        result = await self.db.execute(query)
        return result.scalar_one_or_none()

    async def create(self, followup: FollowUp):
        self.db.add(followup)

        await self.db.commit()
        await self.db.refresh(followup)

        return followup

    async def lock_request(self, key: str):
        lock_id = int.from_bytes(bytes.fromhex(key[:16]), "big", signed=True)
        await self.db.execute(select(func.pg_advisory_xact_lock(lock_id)))
        return await self.db.scalar(select(FollowUp).where(FollowUp.request_key == key))

    async def update(self, followup: FollowUp):
        await self.db.commit()
        await self.db.refresh(followup)

        return followup

    async def delete(self, followup: FollowUp):
        await self.db.delete(followup)

        await self.db.commit()

        return True


from sqlalchemy import select, func, delete, or_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.hcp.models import HCP, Specialization
from app.modules.interaction.models import Interaction
from fastapi import HTTPException


class HCPRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def search_specializations(self, query: str, limit: int):
        return (await self.db.scalars(
            select(Specialization)
            .where(Specialization.name.icontains(query, autoescape=True))
            .order_by(Specialization.name, Specialization.id)
            .limit(limit)
        )).all()

    async def add_specialization(self, name: str):
        statement = (
            insert(Specialization).values(name=name)
            .on_conflict_do_nothing()
            .returning(Specialization)
        )
        result = await self.db.scalar(statement)
        await self.db.commit()
        return result

    async def get_specializations(self, ids: set[int]):
        return (await self.db.scalars(
            select(Specialization)
            .where(Specialization.id.in_(ids))
            .order_by(Specialization.name)
        )).all()

    @staticmethod
    def _specialty_matches(term: str):
        return or_(
            HCP.specialty.icontains(term, autoescape=True),
            HCP.specializations.any(Specialization.name.icontains(term, autoescape=True)),
        )

    async def get_all(self, limit: int, offset: int):
        result = await self.db.execute(
            select(HCP)
            .order_by(HCP.id)
            .offset(offset)
            .limit(limit)
        )

        items = result.scalars().all()

        count_result = await self.db.execute(
            select(func.count()).select_from(HCP)
        )

        total = count_result.scalar_one()

        return items, total

    async def search_hcps(
        self,
        limit: int,
        offset: int,
        name: str | None = None,
        specialty: str | None = None,
        keyword: str | None = None,
        email: str | None = None,
        organization: str | None = None,
        email_exact: bool = False,
        organization_exact: bool = False,
        assigned_to: int | None = None,
    ):
        filters = []
        if assigned_to is not None:
            filters.append(HCP.assigned_to == assigned_to)

        # Name: case-insensitive partial matching.
        if name and name.strip():
            filters.append(
                HCP.name.icontains(name.strip(), autoescape=True)
            )

        # Specialty: case-insensitive partial matching.
        if specialty and specialty.strip():
            filters.append(
                self._specialty_matches(specialty.strip())
            )

        # Email: partial or exact matching.
        if email and email.strip():
            email_value = email.strip()

            if email_exact:
                filters.append(
                    func.lower(HCP.email) == func.lower(email_value)
                )
            else:
                filters.append(
                    HCP.email.icontains(email_value, autoescape=True)
                )

        # Organization: partial or exact matching.
        if organization and organization.strip():
            organization_value = organization.strip()

            if organization_exact:
                filters.append(
                    func.lower(HCP.organization) == func.lower(organization_value)
                )
            else:
                filters.append(
                    HCP.organization.icontains(organization_value, autoescape=True)
                )

        # Keyword: search across all four fields.
        if keyword and keyword.strip():
            term = keyword.strip()

            filters.append(
                or_(
                    HCP.name.icontains(term, autoescape=True),
                    self._specialty_matches(term),
                    HCP.organization.icontains(term, autoescape=True),
                    HCP.email.icontains(term, autoescape=True),
                )
            )

        # Fetch the requested page.
        query = (
            select(HCP)
            .where(*filters)
            .order_by(HCP.id)
            .offset(offset)
            .limit(limit)
        )

        result = await self.db.execute(query)
        items = result.scalars().all()

        # Count all records matching the same filters.
        count_query = (
            select(func.count())
            .select_from(HCP)
            .where(*filters)
        )

        count_result = await self.db.execute(count_query)
        total = count_result.scalar_one()

        return items, total

    async def create(self, hcp: HCP):
        self.db.add(hcp)
        await self.db.commit()
        await self.db.refresh(hcp)

        return hcp

    async def update(self, hcp: HCP):
        await self.db.commit()
        await self.db.refresh(hcp)

        return hcp

    async def delete(self, hcp: HCP):
        await self._check_history(hcp.id)
        await self.db.delete(hcp)
        await self.db.commit()

        return True

    async def delete_if_assigned_to(
        self,
        hcp_id: int,
        user_id: int,
    ) -> bool:
        hcp = await self.get_by_id(hcp_id, assigned_to=user_id, for_update=True)
        if hcp is None:
            return False
        await self._check_history(hcp_id)
        statement = (
            delete(HCP)
            .where(
                HCP.id == hcp_id,
                HCP.assigned_to == user_id,
            )
            .returning(HCP.id)
        )

        result = await self.db.execute(statement)
        deleted_id = result.scalar_one_or_none()

        await self.db.commit()

        return deleted_id is not None

    async def _check_history(self, hcp_id: int) -> None:
        history = await self.db.scalar(
            select(Interaction.id).where(Interaction.hcp_id == hcp_id).limit(1)
        )
        if history is not None:
            raise HTTPException(409, "HCP has interaction history and cannot be deleted")

    async def get_by_id(
        self,
        hcp_id: int,
        assigned_to: int | None = None,
        *,
        for_update: bool = False,
    ):
        query = select(HCP).where(HCP.id == hcp_id)
        if assigned_to is not None:
            query = query.where(HCP.assigned_to == assigned_to)
        if for_update:
            query = query.with_for_update().execution_options(populate_existing=True)
        result = await self.db.execute(query)

        return result.scalar_one_or_none()

    async def assign_hcp(
        self,
        hcp: HCP,
        assigned_to: int | None,
    ) -> HCP:
        hcp.assigned_to = assigned_to

        await self.db.commit()
        await self.db.refresh(hcp)

        return hcp

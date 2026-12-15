from fastapi import HTTPException
from app.modules.auth.repository import UserRepository
from app.modules.hcp.models import HCP
from app.modules.hcp.repository import HCPRepository
from app.modules.hcp.schemas import HCPCreate, HCPPatch, HCPReplace
from app.core.authorization import Permission,has_permission


class HCPService:
    def __init__(
        self,
        repository: HCPRepository,
        user_repository: UserRepository,
    ):
        self.repository = repository
        self.user_repository = user_repository

    async def search_specializations(self, query: str, limit: int):
        return await self.repository.search_specializations(query.strip(), limit)

    async def add_specialization(self, name: str):
        item = await self.repository.add_specialization(" ".join(name.split()))
        if item is None:
            raise HTTPException(409, "This specialization already exists")
        return item

    async def _selected_specializations(self, ids: list[int]):
        unique_ids = set(ids)
        if not unique_ids:
            return []
        items = await self.repository.get_specializations(unique_ids)
        if len(items) != len(unique_ids):
            raise HTTPException(422, "Choose specializations from the catalog")
        return items

    async def get_all_hcps(self, page: int, limit: int):
        offset = (page - 1) * limit

        items, total = await self.repository.get_all(
            limit=limit,
            offset=offset,
        )

        pages = (total + limit - 1) // limit

        return {
            "items": items,
            "page": page,
            "limit": limit,
            "total": total,
            "pages": pages,
        }

    async def search_hcps(
        self,
        page: int,
        limit: int,
        name: str | None = None,
        specialty: str | None = None,
        keyword: str | None = None,
        email: str | None = None,
        organization: str | None = None,
        email_exact: bool = False,
        organization_exact: bool = False,
        assigned_to: int | None = None,
    ):
        offset = (page - 1) * limit

        items, total = await self.repository.search_hcps(
            limit=limit,
            offset=offset,
            name=name,
            specialty=specialty,
            keyword=keyword,
            email=email,
            organization=organization,
            email_exact=email_exact,
            organization_exact=organization_exact,
            assigned_to=assigned_to,
        )

        pages = (total + limit - 1) // limit

        return {
            "items": items,
            "page": page,
            "limit": limit,
            "total": total,
            "pages": pages,
        }

    async def get_hcp_by_id(self, hcp_id: int, assigned_to: int | None = None):
        return await self.repository.get_by_id(hcp_id, assigned_to=assigned_to)

    async def create_hcp(self, hcp_data: HCPCreate, assigned_to: int | None = None):
        hcp = HCP(
            name=hcp_data.name,
            specialty=hcp_data.specialty,
            specializations=await self._selected_specializations(hcp_data.specialization_ids),
            email=hcp_data.email,
            phone=hcp_data.phone,
            organization=hcp_data.organization,
            registration_number=hcp_data.registration_number,
            registration_source=hcp_data.registration_source,
            assigned_to=assigned_to,
        )

        return await self.repository.create(hcp)

    async def update_hcp(
        self,
        hcp_id: int,
        hcp_data: HCPReplace | HCPPatch,
        current_user,
    ):
        hcp = await self.repository.get_by_id(hcp_id, for_update=True)

        if hcp is None:
            return None

        if current_user.role in {"admin", "sales_manager"}:
            # Admin aur sales manager kisi bhi HCP ko update kar sakte hain.
            pass

        elif current_user.role == "field_representative":
            # Field representative sirf assigned HCP update kar sakta hai.
            if hcp.assigned_to != current_user.id:
                raise HTTPException(
                    status_code=403,
                    detail="You can only update HCPs assigned to you.",
                )

        else:
            raise HTTPException(
                status_code=403,
                detail="You do not have permission to update HCPs.",
            )

        fields = hcp_data.model_dump(exclude_unset=True)
        if not fields or ("name" in fields and fields["name"] is None):
            raise HTTPException(422, "Provide an edit and keep the name non-null")
        if "specialization_ids" in fields:
            hcp.specializations = await self._selected_specializations(fields.pop("specialization_ids"))
        for key, value in fields.items():
            setattr(hcp, key, value)

        return await self.repository.update(hcp)

    async def delete_hcp(self, hcp_id: int, current_user):
        if current_user.role in {"admin", "sales_manager"}:
            hcp = await self.repository.get_by_id(hcp_id, for_update=True)

            if hcp is None:
                return None

            await self.repository.delete(hcp)
            return True

        if current_user.role == "field_representative":
            deleted = await self.repository.delete_if_assigned_to(
                hcp_id=hcp_id,
                user_id=current_user.id,
            )

            if deleted:
                return True

            hcp = await self.repository.get_by_id(hcp_id)

            if hcp is None:
                return None

            raise HTTPException(
                status_code=403,
                detail="You can only delete HCPs assigned to you.",
            )

        raise HTTPException(
            status_code=403,
            detail="You do not have permission to delete HCPs.",
        )

    async def assign_hcp(
        self,
        hcp_id: int,
        assigned_to: int | None,
        current_user,
    ):
        if not has_permission(current_user.role , Permission.HCP_ASSIGN):
            raise HTTPException(
                status_code=403,
                detail="You Do Not Have Permission To Assign HCPs",
            )
        hcp = await self.repository.get_by_id(hcp_id, for_update=True)

        if hcp is None:
            return None

        if assigned_to is None:
            return await self.repository.assign_hcp(
                hcp=hcp,
                assigned_to=None,
            )

        user = await self.user_repository.get_by_id(assigned_to)

        if user is None:
            raise HTTPException(
                status_code=404,
                detail="Target user not found.",
            )

        if not user.is_active:
            raise HTTPException(
                status_code=400,
                detail="Cannot assign HCP to an inactive user.",
            )

        if user.role != "field_representative":
            raise HTTPException(
                status_code=400,
                detail="HCP can only be assigned to a field representative.",
            )

        return await self.repository.assign_hcp(
            hcp=hcp,
            assigned_to=user.id,
        )

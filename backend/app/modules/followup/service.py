from fastapi import HTTPException
from hashlib import sha256
from app.modules.auth.repository import UserRepository

from app.modules.followup.models import FollowUp
from app.modules.followup.repository import FollowUpRepository
from app.modules.followup.schemas import FollowUpCreate, FollowUpPatch
from app.modules.interaction.repository import InteractionRepository
from app.core.authorization import Permission,has_permission


class FollowUpService:
    def __init__(
        self, repository: FollowUpRepository, interaction_repository: InteractionRepository,
        user_repository: UserRepository,
    ):
        self.repository = repository
        self.interaction_repository = interaction_repository
        self.user_repository = user_repository

    async def _validate_assignment(self, assigned_to: int, interaction_id: int):
        user = await self.user_repository.get_by_id(assigned_to)
        if user is None or not user.is_active or user.role not in {
            "admin", "sales_manager", "field_representative"
        }:
            raise HTTPException(422, "Select an active CRM user")
        if await self.interaction_repository.get_by_id(interaction_id) is None:
            raise HTTPException(404, "Interaction Not Found")

    async def get_all_followups(self, page: int, limit: int, assignee_id: int | None = None, status: str | None = None):
        offset = (page - 1)*limit
        items,total = await self.repository.get_all(
            limit=limit,
            offset=offset,
            assigned_to=assignee_id,
            status=status,
        )
        pages = (total + limit - 1) // limit
        return{
            "items":items,
            "page":page,
            "limit":limit,
            "total":total,
            "pages":pages
        }

    async def get_followup_by_id(self, followup_id: int, assignee_id: int | None = None):
        return await self.repository.get_by_id(followup_id, assigned_to=assignee_id)

    async def create_followup(
        self, followup_data: FollowUpCreate, assignee_id: int | None = None,
        *, actor_id: int, idempotency_key: str | None = None
    ):
        if assignee_id is not None:
            if followup_data.assigned_to != assignee_id:
                raise HTTPException(status_code=403, detail="You can only assign follow-ups to yourself")
            interaction = await self.interaction_repository.get_by_id(
                followup_data.interaction_id, user_id=assignee_id,
            )
            if interaction is None:
                raise HTTPException(status_code=404, detail="Interaction Not Found")
        else:
            await self._validate_assignment(followup_data.assigned_to, followup_data.interaction_id)

        key = digest = None
        if idempotency_key:
            key = sha256(f"{actor_id}:{idempotency_key}".encode()).hexdigest()
            digest = sha256(followup_data.model_dump_json().encode()).hexdigest()
            previous = await self.repository.lock_request(key)
            if previous is not None:
                if previous.request_hash != digest:
                    raise HTTPException(409, "Request key already used for different follow-up data")
                return previous
        followup = FollowUp(
            request_key=key,
            request_hash=digest,
            interaction_id=followup_data.interaction_id,
            assigned_to=followup_data.assigned_to,
            due_date=followup_data.due_date,
            status=followup_data.status,
            notes=followup_data.notes,
        )

        return await self.repository.create(followup)

    async def update_followup(
        self, followup_id: int, followup_data: FollowUpCreate | FollowUpPatch,
        assignee_id: int | None = None,
    ):

        followup = await self.repository.get_by_id(
            followup_id, assigned_to=assignee_id, for_update=True,
        )

        if followup is None:
            return None

        fields = followup_data.model_dump(exclude_unset=True)
        if not fields or any(value is None and key != "notes" for key, value in fields.items()):
            raise HTTPException(422, "Provide at least one valid follow-up field to edit")
        assigned_to = fields.get("assigned_to", followup.assigned_to)
        interaction_id = fields.get("interaction_id", followup.interaction_id)
        assignment_changed = (
            assigned_to != followup.assigned_to or interaction_id != followup.interaction_id
        )
        if assignee_id is not None and assignment_changed:
            raise HTTPException(
                status_code=403,
                detail="Only an admin or sales manager can reassign or relink a follow-up",
            )

        if assignment_changed:
            await self._validate_assignment(assigned_to, interaction_id)
        for key, value in fields.items():
            setattr(followup, key, value)

        return await self.repository.update(followup)

    async def delete_followup(self, followup_id: int,current_user):
        if not has_permission(current_user.role,Permission.FOLLOWUP_DELETE):
            raise HTTPException(
                status_code=403,
                detail="You Not Have Permissin To Delet Follow-UPs"
            )

        followup = await self.repository.get_by_id(followup_id)

        if followup is None:
            return None

        await self.repository.delete(followup)

        return True

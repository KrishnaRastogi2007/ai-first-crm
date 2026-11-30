from fastapi import HTTPException
from hashlib import sha256

from app.integrations.storage import save_recording, load_recording
from app.modules.hcp.repository import HCPRepository
from app.modules.interaction.models import Interaction
from app.modules.interaction.repository import InteractionRepository
from app.modules.interaction.schemas import InteractionCreate, InteractionPatch
from app.core.authorization import Permission,has_permission


class InteractionService:
    def __init__(self, repository: InteractionRepository, hcp_repository: HCPRepository):
        self.repository = repository
        self.hcp_repository = hcp_repository

    async def get_all_interactions(self, page: int, limit: int, owner_id: int | None = None,
                                   hcp_id: int | None = None, subject: str | None = None):
        offset = (page-1)*limit
        items,total = await self.repository.get_all(
            limit=limit,
            offset=offset,
            user_id=owner_id,
            hcp_id=hcp_id,
            subject=subject,
        )
        pages = (total + limit - 1) // limit

        return{
            "items":items,
            "page":page,
            "limit":limit,
            "total":total,
            "pages":pages,

        }

    async def get_interaction_by_id(self, interaction_id: int, owner_id: int | None = None):
        return await self.repository.get_by_id(interaction_id, user_id=owner_id)

    async def _require_accessible_hcp(self, hcp_id: int, owner_id: int | None):
        hcp = await self.hcp_repository.get_by_id(
            hcp_id, assigned_to=owner_id, for_update=True,
        )
        if hcp is None:
            raise HTTPException(status_code=404, detail="HCP Not Found")

    async def create_interaction(
        self, interaction_data: InteractionCreate, user_id: int, owner_id: int | None = None,
        idempotency_key: str | None = None,
    ):
        await self._require_accessible_hcp(interaction_data.hcp_id, owner_id)
        key = digest = None
        if idempotency_key:
            key = sha256(f"{user_id}:{idempotency_key}".encode()).hexdigest()
            # Preserve request hashes produced before structured visit details existed.
            omitted = set()
            if interaction_data.details is None:
                omitted.add("details")
            if not interaction_data.followups:
                omitted.add("followups")
            digest = sha256(interaction_data.model_dump_json(exclude=omitted).encode()).hexdigest()
            previous = await self.repository.lock_request(key)
            if previous is not None:
                if previous.request_hash != digest:
                    raise HTTPException(409, "Request key was used with different interaction data")
                return previous
        interaction = Interaction(
            request_key=key,
            request_hash=digest,
            hcp_id=interaction_data.hcp_id,
            user_id=user_id,
            interaction_type=interaction_data.interaction_type,
            subject=interaction_data.subject,
            notes=interaction_data.notes,
            details=interaction_data.details.model_dump() if interaction_data.details else None,
            interaction_date=interaction_data.interaction_date,
        )

        if interaction_data.followups:
            return await self.repository.create_with_followups(interaction, interaction_data.followups)
        return await self.repository.create(interaction)

    async def update_interaction(
        self, interaction_id: int, interaction_data: InteractionCreate, owner_id: int | None
    ):
        await self._require_accessible_hcp(interaction_data.hcp_id, owner_id)
        interaction = await self.repository.get_by_id(
            interaction_id, user_id=owner_id, for_update=True,
        )

        if interaction is None:
            return None

        interaction.hcp_id = interaction_data.hcp_id
        interaction.interaction_type = interaction_data.interaction_type
        interaction.subject = interaction_data.subject
        if "notes" in interaction_data.model_fields_set:
            interaction.notes = interaction_data.notes
        if interaction_data.interaction_date is not None:
            interaction.interaction_date = interaction_data.interaction_date

        return await self.repository.update(interaction)

    async def delete_interaction(self, interaction_id: int,current_user):
        if not has_permission(current_user.role,Permission.INTERACTION_DELETE):
            raise HTTPException(
                status_code=403,
                detail="You Not Have Permission To Delete Interaction"
            )
        interaction = await self.repository.get_by_id(interaction_id)

        if interaction is None:
            return None

        await self.repository.delete(interaction)
        return True

    async def patch_interaction(self, interaction_id: int, patch: InteractionPatch, owner_id: int | None):
        existing = await self.repository.get_by_id(interaction_id, user_id=owner_id)
        if existing is None:
            raise HTTPException(404, "Interaction Not Found")
        hcp_id = existing.hcp_id
        await self._require_accessible_hcp(hcp_id, owner_id)
        current = await self.repository.get_by_id(interaction_id, user_id=owner_id, for_update=True)
        if current is None:
            raise HTTPException(404, "Interaction Not Found")
        if current.hcp_id != hcp_id or current.updated_at != patch.expected_updated_at:
            raise HTTPException(409, "Interaction changed. Read the latest version before editing")
        fields = patch.model_dump(exclude_unset=True, exclude={"expected_updated_at"})
        if not fields or any(value is None and key != "notes" for key, value in fields.items()):
            raise HTTPException(422, "Provide at least one valid field to edit")
        for key, value in fields.items():
            setattr(current, key, value)
        return await self.repository.update(current)

    async def save_audio(self, record_id: int, owner: int | None, content: bytes, mime: str):
        record = await self.repository.get_by_id(record_id, user_id=owner)
        if record is None:
            raise HTTPException(404, "Interaction Not Found")
        hcp_id = record.hcp_id
        await self._require_accessible_hcp(hcp_id, owner)
        record = await self.repository.get_by_id(record_id, user_id=owner, for_update=True)
        if record is None or record.hcp_id != hcp_id:
            raise HTTPException(409, "Interaction changed. Retry the upload")
        await save_recording(self.repository.db, record_id, content, mime)

    async def read_audio(self, record_id: int, owner: int | None):
        record = await self.get_interaction_by_id(record_id, owner)
        if record is None:
            raise HTTPException(404, "Interaction Not Found")
        row = await load_recording(self.repository.db, record_id)
        if row is None:
            raise HTTPException(404, "Recording not found")
        return row

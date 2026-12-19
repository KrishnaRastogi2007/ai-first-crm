from fastapi import HTTPException
from hashlib import sha256

from app.modules.hcp.repository import HCPRepository
from app.modules.interaction.location import LOCATION_FIELDS, visit_location
from app.modules.interaction.models import Interaction
from app.modules.interaction.repository import InteractionRepository
from app.modules.interaction.schemas import InteractionCreate, InteractionPatch
from app.core.authorization import Permission,has_permission


class InteractionService:
    def __init__(self, repository: InteractionRepository, hcp_repository: HCPRepository):
        self.repository = repository
        self.hcp_repository = hcp_repository

    async def get_all_interactions(self, page: int, limit: int, owner_id: int | None = None,
                                   hcp_id: int | None = None, subject: str | None = None,
                                   interaction_id: int | None = None, compliance_status: str | None = None):
        offset = (page-1)*limit
        items,total = await self.repository.get_all(
            limit=limit,
            offset=offset,
            user_id=owner_id,
            hcp_id=hcp_id,
            subject=subject,
            interaction_id=interaction_id,
            compliance_status=compliance_status,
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

    async def _discussed_products(self, ids: list[int], existing: list[dict] | None = None):
        # Keep historical names and validate only newly selected catalog entries.
        ordered_ids = list(dict.fromkeys(ids))
        snapshots = {item["id"]: item for item in existing or []}
        new_ids = [product_id for product_id in ordered_ids if product_id not in snapshots]
        if new_ids:
            snapshots.update(await self.repository.approved_products(new_ids))
        if any(product_id not in snapshots for product_id in ordered_ids):
            raise HTTPException(422, "Choose approved products from the catalog")
        return [snapshots[product_id] for product_id in ordered_ids] or None

    async def create_interaction(
        self, interaction_data: InteractionCreate, user_id: int, owner_id: int | None = None,
        idempotency_key: str | None = None,
    ):
        await self._require_accessible_hcp(interaction_data.hcp_id, owner_id)
        key = digest = None
        if idempotency_key:
            key = sha256(f"{user_id}:{idempotency_key}".encode()).hexdigest()
            # Preserve request hashes produced before structured visit details existed.
            # Do not hash a server-generated capture timestamp.
            omitted = {
                field for field in LOCATION_FIELDS
                if interaction_data.interaction_type != "visit"
                or getattr(interaction_data, field) is None
            }
            if interaction_data.details is None:
                omitted.add("details")
            if not interaction_data.followups:
                omitted.add("followups")
            if not interaction_data.product_ids:
                omitted.add("product_ids")
            exclude = dict.fromkeys(omitted, True)
            if interaction_data.details is not None:
                exclude["details"] = {"voice_facts"}
            digest = sha256(interaction_data.model_dump_json(exclude=exclude).encode()).hexdigest()
            previous = await self.repository.lock_request(key)
            if previous is not None:
                if previous.request_hash != digest:
                    raise HTTPException(409, "Request key was used with different interaction data")
                return previous
        interaction = Interaction(
            **visit_location(interaction_data.interaction_type, interaction_data),
            request_key=key,
            request_hash=digest,
            hcp_id=interaction_data.hcp_id,
            user_id=user_id,
            interaction_type=interaction_data.interaction_type,
            subject=interaction_data.subject,
            notes=interaction_data.notes,
            discussed_products=await self._discussed_products(interaction_data.product_ids),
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

        location = visit_location(
            interaction_data.interaction_type, interaction_data, interaction,
            changed_hcp=interaction.hcp_id != interaction_data.hcp_id,
        )
        for field, value in location.items():
            setattr(interaction, field, value)
        interaction.hcp_id = interaction_data.hcp_id
        interaction.interaction_type = interaction_data.interaction_type
        interaction.subject = interaction_data.subject
        if "product_ids" in interaction_data.model_fields_set:
            interaction.discussed_products = await self._discussed_products(
                interaction_data.product_ids, interaction.discussed_products,
            )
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
        fields = patch.model_dump(
            exclude_unset=True, exclude=LOCATION_FIELDS | {"expected_updated_at"}
        )
        location = visit_location(
            patch.interaction_type or current.interaction_type, patch, current,
        )
        if (not fields and not location) or any(
            value is None and key != "notes" for key, value in fields.items()
        ):
            raise HTTPException(422, "Provide at least one valid field to edit")
        fields.update(location)
        if "product_ids" in fields:
            current.discussed_products = await self._discussed_products(
                fields.pop("product_ids"), current.discussed_products,
            )
        sentiment = fields.pop("sentiment", None)
        if sentiment is not None:
            current.details = {**(current.details or {}), "sentiment": sentiment}
        for key, value in fields.items():
            setattr(current, key, value)
        return await self.repository.update(current)

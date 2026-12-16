"""Business rules for compliance."""

from fastapi import HTTPException

from app.modules.compliance.repository import ComplianceRepository
from app.modules.compliance.schemas import Review


class ComplianceService:
    def __init__(self, repository: ComplianceRepository):
        self.repository = repository

    async def read_review(self, interaction_id, user):
        if user.role not in {"admin", "sales_manager", "compliance_officer"}:
            raise HTTPException(403, "Internal compliance review")
        row = await self.repository.get_review({"id": interaction_id})
        if row is None:
            raise HTTPException(404, "Interaction not found")
        return row

    async def save_review(self, interaction_id, review: Review, user):
        if review.status == "flagged" and not review.remark:
            raise HTTPException(422, "Add a remark explaining the flag")
        params = {"id": interaction_id, "actor": user.id, **review.model_dump()}
        if await self.repository.lock_interaction(params) is None:
            raise HTTPException(404, "Interaction not found")
        previous = await self.repository.get_previous_review(params)
        await self.repository.upsert_review(params)
        await self.repository.audit_change(
            user.id,
            "interaction_reviews",
            interaction_id,
            "UPDATE" if previous else "INSERT",
            {"status": (previous or {}).get("status"), "remark_changed": False},
            {
                "status": review.status,
                "remark_changed": review.remark != (previous or {}).get("remark", ""),
            },
        )
        await self.repository.commit()
        return await self.read_review(interaction_id, user)

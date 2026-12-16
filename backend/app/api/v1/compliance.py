"""Read and record internal compliance decisions."""

from fastapi import APIRouter, Depends

from app.core.authorization import Permission
from app.core.dependencies import get_current_user, require_permission
from app.db.database import get_db
from app.modules.compliance.repository import ComplianceRepository
from app.modules.compliance.schemas import Review
from app.modules.compliance.service import ComplianceService

router = APIRouter()


def get_service(db=Depends(get_db)) -> ComplianceService:
    return ComplianceService(ComplianceRepository(db))


@router.get("/interactions/{interaction_id}/compliance")
async def read_review(
    interaction_id: int,
    user=Depends(get_current_user),
    service: ComplianceService = Depends(get_service),
):
    return await service.read_review(interaction_id, user)


@router.put("/interactions/{interaction_id}/compliance")
async def save_review(
    interaction_id: int,
    review: Review,
    user=Depends(require_permission(Permission.COMPLIANCE_REVIEW)),
    service: ComplianceService = Depends(get_service),
):
    return await service.save_review(interaction_id, review, user)

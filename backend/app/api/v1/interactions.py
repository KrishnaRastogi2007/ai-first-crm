from fastapi import APIRouter, Depends, Header, HTTPException,Query
from app.core.authorization import Permission, field_rep_id
from app.core.dependencies import get_interaction_service, require_permission
from app.modules.interaction.schemas import InteractionCreate, InteractionResponse,PaginatedInteractionResponse
from app.modules.interaction.service import InteractionService
from app.modules.interaction.schemas import InteractionPatch
from app.db.database import get_db
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter()


@router.get("/interactions/catalog/materials", response_model=list[str])
async def search_materials(
    query: str = Query(min_length=1, max_length=200),
    db: AsyncSession = Depends(get_db),
    user=Depends(require_permission(Permission.INTERACTION_READ)),
):
    result = await db.scalars(text("""
        SELECT DISTINCT name FROM interactions i
        CROSS JOIN LATERAL json_array_elements_text(i.details->'materials') AS material(name)
        WHERE (CAST(:owner AS integer) IS NULL OR i.user_id=:owner)
          AND strpos(lower(name), lower(:query)) > 0
        ORDER BY name LIMIT 15
    """), {"owner": field_rep_id(user), "query": query})
    return result.all()


@router.patch("/interactions/{id}", response_model=InteractionResponse)
async def patch_interaction(id: int, data: InteractionPatch,
                            service=Depends(get_interaction_service),
                            current_user=Depends(require_permission(Permission.INTERACTION_UPDATE))):
    return await service.patch_interaction(id, data, field_rep_id(current_user))


@router.get("/interactions", response_model=PaginatedInteractionResponse)
async def get_interactions(
    page:int = Query(1,ge=1),
    limit:int = Query(20,ge=1,le=50),
    hcp_id: int | None = Query(None, gt=0),
    subject: str | None = Query(None, min_length=1, max_length=100),
    service: InteractionService = Depends(get_interaction_service),
    current_user=Depends(require_permission(Permission.INTERACTION_READ)),
):
    return await service.get_all_interactions(page, limit, owner_id=field_rep_id(current_user),
                                              hcp_id=hcp_id, subject=subject)


@router.get("/interactions/{id}", response_model=InteractionResponse)
async def get_interaction(
    id: int,
    service: InteractionService = Depends(get_interaction_service),
    current_user=Depends(require_permission(Permission.INTERACTION_READ)),
):
    interaction = await service.get_interaction_by_id(id, owner_id=field_rep_id(current_user))

    if interaction is None:
        raise HTTPException(status_code=404, detail="Interaction Not Found")

    return interaction


@router.post("/interactions", response_model=InteractionResponse)
async def create_interaction(
    interaction_data: InteractionCreate,
    service: InteractionService = Depends(get_interaction_service),
    current_user=Depends(require_permission(Permission.INTERACTION_CREATE)),
    idempotency_key: str | None = Header(None, max_length=128),
):
    return await service.create_interaction(
        interaction_data, current_user.id, owner_id=field_rep_id(current_user),
        idempotency_key=idempotency_key,
    )


@router.put("/interactions/{id}", response_model=InteractionResponse)
async def update_interaction(
    id: int,
    interaction_data: InteractionCreate,
    service: InteractionService = Depends(get_interaction_service),
    current_user=Depends(require_permission(Permission.INTERACTION_UPDATE)),
):
    interaction = await service.update_interaction(
        id, interaction_data, owner_id=field_rep_id(current_user),
    )

    if interaction is None:
        raise HTTPException(status_code=404, detail="Interaction Not Found")

    return interaction


@router.delete("/interactions/{id}")
async def delete_interaction(
    id: int,
    service: InteractionService = Depends(get_interaction_service),
    current_user=Depends(require_permission(Permission.INTERACTION_DELETE)),
):
    interaction = await service.delete_interaction(id)

    if interaction is None:
        raise HTTPException(status_code=404, detail="Interaction Not Found")

    return {"message": "Interaction Deleted Successfully"}

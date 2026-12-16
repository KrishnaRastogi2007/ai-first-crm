from app.api.middleware.rate_limit import shared_limit
from app.modules.interaction.sentiment import Feedback, Result, suggest_sentiment
from app.modules.compliance.schemas import ReviewStatus
from fastapi import Request, APIRouter, Depends, Header, HTTPException,Query
from app.core.authorization import Permission, field_rep_id
from app.core.dependencies import get_interaction_service, require_permission
from app.modules.interaction.schemas import InteractionCreate, InteractionResponse,PaginatedInteractionResponse
from app.modules.interaction.service import InteractionService
from app.modules.interaction.schemas import InteractionPatch
from app.db.database import get_db
from app.integrations.groq import LLMConfigurationError
from app.modules.interaction.summary import summary_text
from app.integrations.llm import LLMProviderError, summarize_notes
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter()


@router.post("/interactions/sentiment", response_model=Result)
async def preview_sentiment(request: Request, feedback: Feedback,
                            user=Depends(require_permission(Permission.INTERACTION_CREATE))):
    if len(feedback.notes) + len(feedback.outcomes) > 12000:
        raise HTTPException(422, "Use manual sentiment for feedback over 12,000 characters")
    await shared_limit(request, "sentiment", 12, principal=str(user.id))
    try:
        return await suggest_sentiment(feedback)
    except (LLMConfigurationError, LLMProviderError, TimeoutError, ValueError):
        raise HTTPException(503, "Suggestion unavailable. Select sentiment manually.") from None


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
    compliance_status: ReviewStatus | None = None,
    interaction_id: int | None = Query(None, gt=0, le=2147483647),
    subject: str | None = Query(None, min_length=1, max_length=100),
    service: InteractionService = Depends(get_interaction_service),
    current_user=Depends(require_permission(Permission.INTERACTION_READ)),
):
    if compliance_status and current_user.role not in {"admin", "sales_manager", "compliance_officer"}:
        raise HTTPException(403, "Internal compliance filter")
    return await service.get_all_interactions(
        page, limit, owner_id=field_rep_id(current_user), hcp_id=hcp_id, subject=subject,
        interaction_id=interaction_id, compliance_status=compliance_status,
    )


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


@router.post("/interactions/{id}/summary", response_model=InteractionResponse)
async def generate_meeting_summary(
    id: int,
    service: InteractionService = Depends(get_interaction_service),
    user=Depends(require_permission(Permission.INTERACTION_UPDATE)),
    db: AsyncSession = Depends(get_db),
):
    actor_id, owner_id = user.id, field_rep_id(user)
    record = await service.get_interaction_by_id(id, owner_id)
    if record is None:
        raise HTTPException(404, "Interaction Not Found")
    if record.meeting_summary:
        return record
    notes = summary_text({
        "subject": record.subject, "notes": record.notes, "details": record.details,
        "interaction_type": record.interaction_type, "interaction_date": record.interaction_date,
        "discussed_products": record.discussed_products,
    })
    if record.interaction_type.lower() != "meeting" or not notes:
        raise HTTPException(422, "Add meeting notes, products or discussion details before generating a meeting summary")
    hcp_id, subject, version = record.hcp_id, record.subject, record.updated_at
    await service._require_accessible_hcp(hcp_id, owner_id)
    await db.rollback()
    try:
        summary = await summarize_notes(subject, notes)
    except LLMConfigurationError:
        raise HTTPException(503, "Groq is not configured for meeting summaries") from None
    except LLMProviderError:
        raise HTTPException(502, "Summary provider unavailable. Try again.") from None
    await service._require_accessible_hcp(hcp_id, owner_id)
    current = await service.repository.get_by_id(id, user_id=owner_id, for_update=True)
    if current is None:
        raise HTTPException(404, "Interaction Not Found")
    if current.updated_at != version or current.hcp_id != hcp_id:
        raise HTTPException(409, "Interaction changed. Reopen it before generating a summary.")
    if current.meeting_summary:
        return current
    await db.execute(text("""
        UPDATE interactions SET meeting_summary=:summary, summary_available_at=NULL WHERE id=:id
    """), {"id": id, "summary": summary})
    await db.execute(text("""
        INSERT INTO audit_events(actor_id, resource, record_id, action, changes, source)
        VALUES (:actor, 'interactions', :id, 'UPDATE',
                jsonb_build_object('meeting_summary', jsonb_build_object('changed',true)), 'ai')
    """), {"actor": actor_id, "id": id})
    await db.commit()
    await db.refresh(current)
    return current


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
    interaction = await service.delete_interaction(id,current_user)

    if interaction is None:
        raise HTTPException(status_code=404, detail="Interaction Not Found")

    return {"message": "Interaction Deleted Successfully"}

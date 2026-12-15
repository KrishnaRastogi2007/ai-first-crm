"""Read and record internal compliance decisions."""
import json

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from app.core.authorization import Permission
from app.core.dependencies import get_current_user, require_permission
from app.db.database import get_db

router = APIRouter()
ReviewStatus = Literal["pending_review", "verified", "flagged"]


class Review(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    status: ReviewStatus
    remark: str = Field(default="", max_length=4000)


async def audit_change(db, user_id, resource, record_id, action, previous, current):
    changes = {key: {"old": previous.get(key), "new": value}
               for key, value in current.items() if previous.get(key) != value}
    if changes:
        await db.execute(text("""
            INSERT INTO audit_events(actor_id, resource, record_id, action, changes, source)
            VALUES (:actor, :resource, :id, :action, CAST(:changes AS jsonb), 'api')
        """), {"actor": user_id, "resource": resource, "id": record_id,
               "action": action, "changes": json.dumps(changes)})


@router.get("/interactions/{interaction_id}/compliance")
async def read_review(interaction_id: int, user=Depends(get_current_user), db=Depends(get_db)):
    if user.role not in {"admin", "sales_manager", "compliance_officer"}:
        raise HTTPException(403, "Internal compliance review")
    result = await db.execute(text("""
        SELECT coalesce(r.status, 'pending_review') AS status, coalesce(r.remark, '') AS remark,
               r.updated_at, u.name AS reviewer
        FROM interactions i LEFT JOIN interaction_reviews r ON r.interaction_id=i.id
        LEFT JOIN users u ON u.id=r.reviewer_id WHERE i.id=:id
    """), {"id": interaction_id})
    row = result.mappings().first()
    if row is None:
        raise HTTPException(404, "Interaction not found")
    return row


@router.put("/interactions/{interaction_id}/compliance")
async def save_review(interaction_id: int, review: Review,
                      user=Depends(require_permission(Permission.COMPLIANCE_REVIEW)), db=Depends(get_db)):
    if review.status == "flagged" and not review.remark:
        raise HTTPException(422, "Add a remark explaining the flag")
    params = {"id": interaction_id, "actor": user.id, **review.model_dump()}
    if await db.scalar(text("SELECT id FROM interactions WHERE id=:id FOR UPDATE"), params) is None:
        raise HTTPException(404, "Interaction not found")
    previous = (await db.execute(text(
        "SELECT status, remark FROM interaction_reviews WHERE interaction_id=:id"
    ), params)).mappings().first()
    await db.execute(text("""
        INSERT INTO interaction_reviews(interaction_id, status, remark, reviewer_id)
        VALUES (:id, :status, :remark, :actor)
        ON CONFLICT(interaction_id) DO UPDATE SET status=excluded.status, remark=excluded.remark,
            reviewer_id=excluded.reviewer_id, updated_at=now()
    """), params)
    await audit_change(db, user.id, "interaction_reviews", interaction_id, "UPDATE" if previous else "INSERT",
                       {"status": (previous or {}).get("status"), "remark_changed": False},
                       {"status": review.status, "remark_changed": review.remark != (previous or {}).get("remark", "")})
    await db.commit()
    return await read_review(interaction_id, user, db)

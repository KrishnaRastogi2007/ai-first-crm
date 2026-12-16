"""Database queries for compliance."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.repository import audit_change


class ComplianceRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_review(self, params: dict):
        result = await self.db.execute(
            text("""
            SELECT coalesce(r.status, 'pending_review') AS status, coalesce(r.remark, '') AS remark,
                   r.updated_at, u.name AS reviewer
            FROM interactions i LEFT JOIN interaction_reviews r ON r.interaction_id=i.id
            LEFT JOIN users u ON u.id=r.reviewer_id WHERE i.id=:id
        """),
            params,
        )
        return result.mappings().first()

    async def upsert_review(self, params: dict):
        await self.db.execute(
            text("""
            INSERT INTO interaction_reviews(interaction_id, status, remark, reviewer_id)
            VALUES (:id, :status, :remark, :actor)
            ON CONFLICT(interaction_id) DO UPDATE SET status=excluded.status, remark=excluded.remark,
                reviewer_id=excluded.reviewer_id, updated_at=now()
        """),
            params,
        )

    async def get_previous_review(self, params: dict):
        result = await self.db.execute(
            text(
                "SELECT status, remark FROM interaction_reviews WHERE interaction_id=:id"
            ),
            params,
        )
        return result.mappings().first()

    async def lock_interaction(self, params: dict):
        return await self.db.scalar(
            text("SELECT id FROM interactions WHERE id=:id FOR UPDATE"), params
        )

    async def commit(self):
        await self.db.commit()

    async def audit_change(
        self, actor_id, resource, record_id, action, previous, current
    ):
        await audit_change(
            self.db, actor_id, resource, record_id, action, previous, current
        )

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def fetch_events(db: AsyncSession, before: int | None, limit: int):
    result = await db.execute(text("""
        SELECT id, actor_id, resource, record_id, action, created_at, changes, source FROM audit_events
        WHERE CAST(:before AS bigint) IS NULL OR id < :before
        ORDER BY id DESC LIMIT :limit
    """), {"before": before, "limit": limit})
    return result.mappings().all()

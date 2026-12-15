from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def fetch_events(db: AsyncSession, before: int | None, limit: int, **filters):
    result = await db.execute(text("""
        SELECT id, actor_id, actor_name, actor_role, resource, record_id, action, created_at,
               (changes - ARRAY['email','phone','notes','transcript','remark']) ||
               CASE WHEN changes ? 'notes' THEN jsonb_build_object('notes', jsonb_build_object('changed', true))
                    ELSE '{}'::jsonb END AS changes, source
          FROM audit_events
         WHERE (CAST(:before AS bigint) IS NULL OR id < :before)
           AND (CAST(:actor AS text) IS NULL OR strpos(lower(actor_name), lower(:actor)) > 0)
           AND (CAST(:role AS text) IS NULL OR actor_role = :role)
           AND (CAST(:action AS text) IS NULL OR action = :action)
           AND (CAST(:from_date AS date) IS NULL OR created_at >= CAST(:from_date AS date)::timestamp AT TIME ZONE 'UTC')
           AND (CAST(:to_date AS date) IS NULL OR created_at < (CAST(:to_date AS date) + 1)::timestamp AT TIME ZONE 'UTC')
         ORDER BY id DESC LIMIT :limit
    """), {"before": before, "limit": limit, **filters})
    return result.mappings().all()

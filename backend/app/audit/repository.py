import json

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def fetch_events(db: AsyncSession, before: int | None, limit: int, **filters):
    result = await db.execute(
        text("""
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
    """),
        {"before": before, "limit": limit, **filters},
    )
    return result.mappings().all()


async def audit_change(db, user_id, resource, record_id, action, previous, current):
    changes = {
        key: {"old": previous.get(key), "new": value}
        for key, value in current.items()
        if previous.get(key) != value
    }
    if changes:
        await db.execute(
            text("""
            INSERT INTO audit_events(actor_id, resource, record_id, action, changes, source)
            VALUES (:actor, :resource, :id, :action, CAST(:changes AS jsonb), 'api')
        """),
            {
                "actor": user_id,
                "resource": resource,
                "id": record_id,
                "action": action,
                "changes": json.dumps(changes),
            },
        )

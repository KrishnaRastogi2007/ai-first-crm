from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def claim_due_reminder(db: AsyncSession):
    return (await db.execute(text("""
        SELECT f.id, u.email FROM followups f JOIN users u ON u.id=f.assigned_to
        WHERE u.is_active AND f.status IN ('pending','in_progress')
          AND f.due_date <= now() AND f.reminder_sent_at IS NULL
          AND (f.reminder_retry_at IS NULL OR f.reminder_retry_at <= now())
        ORDER BY f.due_date, f.id LIMIT 1 FOR UPDATE OF f SKIP LOCKED
    """))).first()


async def defer_reminder(db: AsyncSession, reminder_id: int):
    await db.execute(text(
        "UPDATE followups SET reminder_retry_at=now()+interval '15 minutes' WHERE id=:id"
    ), {"id": reminder_id})


async def complete_reminder(db: AsyncSession, reminder_id: int):
    await db.execute(text("UPDATE followups SET reminder_sent_at=now() WHERE id=:id"), {"id": reminder_id})

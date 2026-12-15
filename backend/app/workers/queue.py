from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def claim_due_reminder(db: AsyncSession):
    return (await db.execute(text("""
        SELECT f.id, u.email, f.reminder_attempts AS attempts FROM followups f JOIN users u ON u.id=f.assigned_to
        WHERE u.is_active AND f.status IN ('pending','in_progress')
          AND f.reminder_failed_at IS NULL AND f.due_date <= now() AND f.reminder_sent_at IS NULL
          AND (f.reminder_retry_at IS NULL OR f.reminder_retry_at <= now())
        ORDER BY f.due_date, f.id LIMIT 1 FOR UPDATE OF f SKIP LOCKED
    """))).first()


async def complete_reminder(db: AsyncSession, reminder_id: int):
    await db.execute(text("UPDATE followups SET reminder_sent_at=now() WHERE id=:id"), {"id": reminder_id})


async def record_delivery(db, message_id, kind, record_id):
    # An early webhook may have already recorded the final status.
    await db.execute(text("""
        INSERT INTO mail_delivery(message_id, kind, record_id, status)
        VALUES (:message_id, :kind, :record_id, 'accepted')
        ON CONFLICT(message_id) DO UPDATE SET kind=excluded.kind, record_id=excluded.record_id
    """), {"message_id": message_id, "kind": kind, "record_id": record_id})


async def mark_failure(db, kind, record_id, attempt, retry):
    delay = 60 * 2 ** (attempt - 1) if retry else None
    if kind == "reset":
        query = """
            UPDATE reset_mail_jobs SET attempts=:attempt,
                failed_at=CASE WHEN :failed THEN now() END,
                available_at=now()+make_interval(secs => :delay)
            WHERE user_id=:id
        """
    else:
        query = """
            UPDATE followups SET reminder_attempts=:attempt,
                reminder_failed_at=CASE WHEN :failed THEN now() END,
                reminder_retry_at=now()+make_interval(secs => :delay)
            WHERE id=:id
        """
    await db.execute(text(query), {"attempt": attempt, "failed": not retry,
                                   "delay": delay or 0, "id": record_id})

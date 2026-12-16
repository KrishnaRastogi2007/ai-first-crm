"""Database queries for mail."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class MailRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def record_status(self, params: dict):
        await self.db.execute(
            text("""
            INSERT INTO mail_delivery(message_id, status) VALUES (:id, :status)
            ON CONFLICT(message_id) DO UPDATE SET status=excluded.status, updated_at=now()
            WHERE mail_delivery.status IN ('accepted','soft_bounce','deferred')
              AND mail_delivery.status <> excluded.status
        """),
            params,
        )

    async def record_activity(self, params: dict):
        await self.db.execute(
            text("""
            INSERT INTO mail_delivery(message_id, status, sent_at, error_at, complaint_at)
            VALUES (:id, 'accepted', :sent, :error, :complaint)
            ON CONFLICT(message_id) DO UPDATE SET
                sent_at=least(mail_delivery.sent_at, excluded.sent_at),
                error_at=greatest(mail_delivery.error_at, excluded.error_at),
                complaint_at=least(mail_delivery.complaint_at, excluded.complaint_at)
        """),
            params,
        )

    async def list_deliveries(self, params: dict):
        result = await self.db.execute(
            text("""
            SELECT kind, record_id, status, sent_at, error_at, complaint_at,
                   greatest(updated_at, sent_at, error_at, complaint_at) AS last_activity
            FROM mail_delivery
            WHERE (CAST(:kind AS text) IS NULL OR kind = :kind)
              AND (CAST(:status AS text) IS NULL OR status = :status)
              AND (CAST(:activity AS text) IS NULL OR
                   (:activity = 'error' AND error_at IS NOT NULL) OR
                   (:activity = 'complaint' AND complaint_at IS NOT NULL))
            ORDER BY last_activity DESC, message_id DESC
            LIMIT :size OFFSET :offset
        """),
            params,
        )
        return result.mappings().all()

    async def commit(self):
        await self.db.commit()

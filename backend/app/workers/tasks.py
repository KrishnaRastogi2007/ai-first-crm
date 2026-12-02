"""Process queued password resets and follow-up reminders."""
import asyncio
import logging
import secrets
from hashlib import sha256
from urllib.parse import urlencode
from sqlalchemy import text
from app.modules.auth.repository import UserRepository
from app.workers.queue import claim_due_reminder, complete_reminder, defer_reminder
from app.core.config import settings
from app.db.database import SessionLocal
from app.integrations.mail import mail_is_configured, send_mail

logger = logging.getLogger(__name__)


async def send_due_reminder() -> bool:
    async with SessionLocal.begin() as db:
        row = await claim_due_reminder(db)
        if row is None:
            return False
        try:
            await send_mail(row.email, "CRM follow-up due", f"Follow-up #{row.id} is due. Open the CRM for details.")
        except Exception as error:
            logger.warning("Reminder %s deferred (%s)", row.id, type(error).__name__)
            await defer_reminder(db, row.id)
            return True
        await complete_reminder(db, row.id)
        return True


async def send_reset_email() -> bool:
    async with SessionLocal.begin() as db:
        job = (await db.execute(text("""
            SELECT user_id, token_version, requested_at > now()-interval '20 minutes' AS fresh
            FROM reset_mail_jobs WHERE available_at <= now()
            ORDER BY available_at LIMIT 1 FOR UPDATE SKIP LOCKED
        """))).first()
        if job is None:
            return False
        repository = UserRepository(db)
        user = await repository.get_by_id(job.user_id)
        if user and user.is_active and user.token_version == job.token_version and job.fresh:
            token = secrets.token_urlsafe(32)
            url = settings.PASSWORD_RESET_URL + "#" + urlencode({"token": token})
            try:
                await send_mail(user.email, "Reset your CRM password",
                                f"Open this link within 20 minutes to reset your password.\n\n{url}")
            except Exception as error:
                logger.warning("Password reset email deferred (%s)", type(error).__name__)
                await db.execute(text("UPDATE reset_mail_jobs SET available_at=now()+interval '1 minute' WHERE user_id=:uid"), {"uid": job.user_id})
                return True
            await repository.save_reset_token(user, sha256(token.encode()).hexdigest())
        await db.execute(text("DELETE FROM reset_mail_jobs WHERE user_id=:uid"), {"uid": job.user_id})
        return True


async def run():
    if not mail_is_configured():
        raise RuntimeError("Configure BREVO_API_KEY and MAIL_FROM")
    logger.info("Brevo mail worker started")
    while True:
        try:
            processed_reset = await send_reset_email()
            if await send_due_reminder() or processed_reset:
                continue
        except Exception as error:
            logger.error("Mail queue processing failed (%s)", type(error).__name__)
        await asyncio.sleep(15)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(run())

"""Process queued password resets and follow-up reminders."""
import asyncio
import logging
import secrets
import base64
import hmac

import httpx
from hashlib import sha256
from urllib.parse import urlencode
from sqlalchemy import text
from app.modules.auth.repository import UserRepository
from app.workers.queue import claim_due_reminder, complete_reminder, mark_failure, record_delivery
from app.core.config import settings
from app.db.database import SessionLocal
from app.integrations.mail import mail_is_configured, send_mail

logger = logging.getLogger(__name__)


def reset_token(user_id, nonce):
    # A DB nonce alone cannot reconstruct the link. Domain-separate the signing key.
    payload = f"crm-password-reset:v1:{user_id}:{nonce}".encode()
    digest = hmac.digest(settings.JWT_SECRET_KEY.encode(), payload, "sha256")
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


async def deliver(db, kind, record_id, attempts, email, subject, body):
    try:
        message_id = await send_mail(email, subject, body)
    except (httpx.HTTPError, ValueError) as error:
        status = error.response.status_code if isinstance(error, httpx.HTTPStatusError) else None
        transient = status is None or status in (408, 429) or status >= 500
        retry = transient and attempts < 4
        await mark_failure(db, kind, record_id, attempts + 1, retry)
        logger.log(logging.WARNING if retry else logging.ERROR,
                   "Mail %s #%s attempt %s status=%s retry=%s",
                   kind, record_id, attempts + 1, status, retry)
        return False
    await record_delivery(db, message_id, kind, record_id)
    return True


async def send_due_reminder() -> bool:
    async with SessionLocal.begin() as db:
        row = await claim_due_reminder(db)
        if row is None:
            return False
        if await deliver(db, "reminder", row.id, row.attempts, row.email, "CRM follow-up due",
                         f"Follow-up #{row.id} is due. Open the CRM for details."):
            await complete_reminder(db, row.id)
        return True


async def send_reset_email() -> bool:
    # Commit the token before contacting Brevo, including for pre-migration jobs.
    async with SessionLocal.begin() as db:
        job = (await db.execute(text("""
            SELECT user_id, token_version, attempts, nonce,
                   requested_at > now()-interval '20 minutes' AS fresh
            FROM reset_mail_jobs WHERE available_at <= now() AND failed_at IS NULL
            ORDER BY available_at LIMIT 1 FOR UPDATE SKIP LOCKED
        """))).first()
        if job is None:
            return False
        repository = UserRepository(db)
        user = await repository.get_by_id(job.user_id)
        params = {"uid": job.user_id}
        remove = text("DELETE FROM reset_mail_jobs WHERE user_id=:uid")
        if not job.fresh or not user or not user.is_active or user.token_version != job.token_version:
            await db.execute(remove, params)
            return True
        nonce = job.nonce or secrets.token_urlsafe(32)
        token = reset_token(job.user_id, nonce)
        digest = sha256(token.encode()).hexdigest()
        params["nonce"] = nonce
        if job.nonce is None:
            await db.execute(text("UPDATE reset_mail_jobs SET nonce=:nonce WHERE user_id=:uid"), params)
            await repository.save_reset_token(user, digest)

    async with SessionLocal.begin() as db:
        current = (await db.execute(text("""
            SELECT u.email, j.attempts FROM reset_mail_jobs j JOIN users u ON u.id=j.user_id
            WHERE j.user_id=:uid AND j.nonce=:nonce AND j.available_at<=now()
              AND j.failed_at IS NULL FOR UPDATE OF j SKIP LOCKED
        """), params)).first()
        if current is None:
            return True
        remaining = await UserRepository(db).reset_token_lifetime(digest)
        if not remaining:
            await db.execute(remove, params)
            return True
        url = settings.PASSWORD_RESET_URL + "#" + urlencode({"token": token})
        body = f"This reset link expires 20 minutes after it was created.\n\n{url}"
        if await deliver(db, "reset", job.user_id, current.attempts, current.email,
                         "Reset your CRM password", body):
            await db.execute(remove, params)
        return True


async def run():
    if not mail_is_configured():
        raise RuntimeError("Configure BREVO_API_KEY and MAIL_FROM")
    logger.info("Brevo mail worker started")
    while True:
        try:
            async with SessionLocal.begin() as db:
                await db.execute(text("""
                    INSERT INTO mail_heartbeat VALUES (true, now())
                    ON CONFLICT(singleton) DO UPDATE SET seen_at=now()
                """))
            processed_reset = await send_reset_email()
            if await send_due_reminder() or processed_reset:
                continue
        except Exception as error:
            logger.error("Mail queue processing failed (%s)", type(error).__name__)
        await asyncio.sleep(15)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(run())

"""Generate meeting summaries when the summaries worker profile is enabled."""
import asyncio
import logging

from sqlalchemy import text

from app.core.config import settings
from app.db.database import SessionLocal
from app.integrations.groq import api_key
from app.modules.interaction.summary import summary_text
from app.integrations.llm import summarize_notes


async def summarize_next_meeting() -> bool:
    async with SessionLocal.begin() as db:
        job = (await db.execute(text("""
            UPDATE interactions SET summary_available_at = clock_timestamp() + interval '5 minutes'
            WHERE id = (SELECT id FROM interactions WHERE summary_available_at <= now()
                        ORDER BY summary_available_at, id LIMIT 1 FOR UPDATE SKIP LOCKED)
            RETURNING id, subject, notes, summary_available_at, interaction_type, interaction_date,
                      details, discussed_products
        """))).first()
    if job is None:
        return False

    summary = await summarize_notes(job.subject, summary_text(job._mapping))
    async with SessionLocal.begin() as db:
        # A concurrent edit or a new lease invalidates this result.
        result = await db.execute(text("""
            UPDATE interactions SET meeting_summary=:summary, summary_available_at=NULL
            WHERE id=:id AND summary_available_at=:lease
            RETURNING id
        """), {"id": job.id, "lease": job.summary_available_at, "summary": summary})
        if result.scalar_one_or_none() is not None:
            await db.execute(text("""
                INSERT INTO audit_events(resource, record_id, action, changes, source)
                VALUES ('interactions', :id, 'UPDATE',
                        jsonb_build_object('meeting_summary', jsonb_build_object('changed',true)), 'ai')
            """), {"id": job.id})
    return True


async def run():
    api_key()
    while True:
        try:
            if await summarize_next_meeting():
                await asyncio.sleep(settings.SUMMARY_WORKER_MIN_INTERVAL_SECONDS)
                continue
        except Exception as error:
            logging.error("Meeting summary deferred (%s)", type(error).__name__)
        await asyncio.sleep(30)


if __name__ == "__main__":
    asyncio.run(run())

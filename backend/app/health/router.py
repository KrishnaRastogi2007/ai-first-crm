"""Application liveness and readiness endpoints."""

import asyncio
from functools import lru_cache
from pathlib import Path
from alembic.script import ScriptDirectory

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.db.database import engine

router = APIRouter(tags=["Health"])
READINESS_TIMEOUT_SECONDS = 5


@lru_cache
def schema_heads() -> set[str]:
    migrations = Path(__file__).resolve().parents[2] / "alembic"
    return set(ScriptDirectory(str(migrations)).get_heads())


@router.get("/health")
async def health_check() -> dict[str, str]:
    """Check whether the application is responding."""
    return {
        "status": "healthy",
    }


@router.get("/ready")
async def readiness_check() -> dict[str, str]:
    """Check whether the database is available."""
    try:
        async with asyncio.timeout(READINESS_TIMEOUT_SECONDS):
            async with engine.connect() as connection:
                database_name = await connection.scalar(text("SELECT current_database()"))
                revisions = await connection.scalars(text("SELECT version_num FROM alembic_version"))
                if set(revisions) != schema_heads():
                    raise HTTPException(503, "Database migrations are pending")

    except (OSError, TimeoutError, SQLAlchemyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is not ready",
        ) from exc

    return {
        "status": "ready",
        "database": "available",
        "database_name": database_name,
    }


@router.get("/health/mail")
async def mail_health():
    """Independent probe for stalled workers, delayed work and recent failures."""
    try:
        async with asyncio.timeout(READINESS_TIMEOUT_SECONDS):
            async with engine.connect() as connection:
                healthy = await connection.scalar(text("""
                    SELECT EXISTS (SELECT FROM mail_heartbeat WHERE seen_at > now()-interval '2 minutes')
                    AND NOT EXISTS (SELECT FROM reset_mail_jobs WHERE
                        (failed_at IS NULL AND available_at < now()-interval '2 minutes')
                        OR failed_at > now()-interval '1 hour')
                    AND NOT EXISTS (SELECT FROM followups f JOIN users u ON u.id=f.assigned_to
                        WHERE u.is_active AND f.status IN ('pending','in_progress')
                        AND f.reminder_sent_at IS NULL AND
                        ((f.reminder_failed_at IS NULL AND greatest(f.due_date, f.reminder_retry_at)
                            < now()-interval '5 minutes')
                         OR f.reminder_failed_at > now()-interval '1 hour'))
                """))
    except (OSError, TimeoutError, SQLAlchemyError):
        healthy = False
    if not healthy:
        raise HTTPException(503, "Mail worker or queue needs attention")
    return {"status": "healthy"}

"""Purge expired private draft data with bounded, multi-worker-safe batches."""

import asyncio
import logging

from sqlalchemy.exc import SQLAlchemyError

from app.db.database import SessionLocal
from app.modules.interaction.voice_service import expire_voice_drafts

logger = logging.getLogger(__name__)


async def purge_expired_voice_data():
    while True:
        try:
            async with SessionLocal.begin() as db:
                processed = await expire_voice_drafts(db)
            if processed == 50:
                await asyncio.sleep(1)
                continue
        except (SQLAlchemyError, OSError, TimeoutError) as error:
            logger.warning("Voice draft cleanup deferred (%s)", type(error).__name__)
        await asyncio.sleep(60)

import asyncio
import logging

from sqlalchemy.exc import SQLAlchemyError

from app.db.database import SessionLocal
from app.modules.chat.repository import expire_chats

logger = logging.getLogger(__name__)


async def purge_expired_chats():
    while True:
        try:
            async with SessionLocal.begin() as db:
                await expire_chats(db)
        except (SQLAlchemyError, OSError, TimeoutError) as error:
            logger.warning("Chat cleanup deferred (%s)", type(error).__name__)
        await asyncio.sleep(60)

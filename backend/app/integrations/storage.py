from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def save_recording(db: AsyncSession, record_id: int, content: bytes, mime: str) -> None:
    await db.execute(text("""
        INSERT INTO interaction_audio(interaction_id, content, mime_type) VALUES (:id,:content,:mime)
        ON CONFLICT(interaction_id) DO UPDATE SET content=excluded.content, mime_type=excluded.mime_type
    """), {"id": record_id, "content": content, "mime": mime})
    await db.commit()


async def load_recording(db: AsyncSession, record_id: int):
    return (await db.execute(text(
        "SELECT content, mime_type FROM interaction_audio WHERE interaction_id=:id"
    ), {"id": record_id})).first()

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def recent_turns(db: AsyncSession, params: dict):
    rows = await db.execute(text("""
            SELECT question, reply FROM chat_turns
            WHERE user_id=:user_id AND conversation_id=:cid
              AND created_at > now() - interval '24 hours' ORDER BY id DESC LIMIT 12
        """), params)
    return reversed(rows.all())


async def save_turn(db: AsyncSession, params: dict, message: str, reply: str):
    await db.execute(text("""
        INSERT INTO chat_turns(user_id, conversation_id, question, reply)
        VALUES (:user_id, :cid, :question, :reply)
    """), {**params, "question": message, "reply": reply})
    await db.commit()

async def committed_actions(db: AsyncSession, user_id: int, key: str):
    rows = await db.execute(text("""
        SELECT 'Interaction', id FROM interactions WHERE user_id=:uid AND request_key=:key
        UNION ALL SELECT 'Follow-up', id FROM followups WHERE request_key=:key
    """), {"uid": user_id, "key": key})
    return [f"{kind} #{record_id}" for kind, record_id in rows]



async def history_page(db: AsyncSession, user_id: int, before: int | None):
    rows = (await db.execute(text("""
        SELECT id, question, reply, created_at FROM chat_turns
        WHERE user_id=:uid AND created_at > now() - interval '24 hours'
          AND (CAST(:before AS bigint) IS NULL OR id < :before)
        ORDER BY id DESC LIMIT 21
    """), {"uid": user_id, "before": before})).mappings().all()
    return {"items": rows[:20], "next": rows[19].id if len(rows) > 20 else None}


async def expire_chats(db: AsyncSession):
    await db.execute(text("""
        DELETE FROM chat_turns WHERE id IN (
            SELECT id FROM chat_turns WHERE created_at <= now() - interval '24 hours'
            ORDER BY created_at LIMIT 500 FOR UPDATE SKIP LOCKED
        )
    """))

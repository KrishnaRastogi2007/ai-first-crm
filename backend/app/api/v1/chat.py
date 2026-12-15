
import asyncio
import logging
from hashlib import sha256
from uuid import UUID
from app.modules.chat.repository import recent_turns, save_turn, committed_actions, history_page
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.database import get_db

from fastapi import APIRouter, Depends, Header, Query, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import BaseModel, Field

from app.agents.hcp_agent.graph import hcp_graph
from app.core.authorization import Permission
from app.api.middleware.rate_limit import limit_chat
from app.core.dependencies import require_permission

logger = logging.getLogger(__name__)

router = APIRouter()

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/v1/auth/login"
)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: UUID | None = None


class ChatResponse(BaseModel):
    reply: str


@router.get("/chat/history")
async def chat_history(
    before: int | None = Query(None, gt=0, le=9223372036854775807),
    current_user=Depends(require_permission(Permission.CHAT_USE)),
    db: AsyncSession = Depends(get_db),
):
    return await history_page(db, current_user.id, before)


@router.post("/chat", response_model=ChatResponse, dependencies=[Depends(limit_chat)])
async def chat(
    data: ChatRequest,
    access_token: str = Depends(oauth2_scheme),
    current_user=Depends(require_permission(Permission.CHAT_USE)),
    idempotency_key: str | None = Header(None, max_length=128),
    db: AsyncSession = Depends(get_db),
):
    message = data.message.strip()

    if not message:
        raise HTTPException(
            status_code=422,
            detail="Message cannot be empty.",
        )

    user_id = current_user.id
    history = []
    if data.conversation_id:
        params = {"user_id": user_id, "cid": str(data.conversation_id)}
        for question, reply in await recent_turns(db, params):
            history.extend([HumanMessage(content=question), AIMessage(content=reply)])
    await db.commit()  # Release the connection before model and tool calls.
    try:
        async with asyncio.timeout(55):
            result = await hcp_graph.ainvoke(
                {"messages": [*history, HumanMessage(content=message)]},
                config={
                    "recursion_limit": 12,
                    "configurable": {
                        "__crm_access_token": access_token,
                        "idempotency_key": idempotency_key,
                    },
                },
            )
    except Exception as exc:
        logger.warning("HCP chat agent execution failed (%s)", type(exc).__name__)
        if idempotency_key:
            key = sha256(f"{user_id}:{idempotency_key}".encode()).hexdigest()
            saved = await committed_actions(db, user_id, key)
            if saved:
                reply = f"Saved {', '.join(saved)}. The AI reply was interrupted."
                if data.conversation_id:
                    await save_turn(db, params, message, reply)
                return ChatResponse(reply=reply)
        if isinstance(exc, TimeoutError):
            raise HTTPException(504, "The AI request timed out") from None
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI agent could not complete the request.",
        ) from None

    messages = result.get("messages", [])

    if not messages:
        logger.error("HCP chat agent returned no messages")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI agent returned no response.",
        )

    reply = messages[-1].content
    if isinstance(reply, list):
        reply = "\n".join(
            block if isinstance(block, str) else block["text"]
            for block in reply
            if isinstance(block, str) or (
                isinstance(block, dict) and block.get("type") == "text"
                and isinstance(block.get("text"), str)
            )
        )

    if not isinstance(reply, str) or not reply.strip():
        logger.error("HCP chat agent returned an unsupported response type")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI agent returned an unsupported response.",
        )

    if data.conversation_id:
        await save_turn(db, params, message, reply)
    return ChatResponse(reply=reply)

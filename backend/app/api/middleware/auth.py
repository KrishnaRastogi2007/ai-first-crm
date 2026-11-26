from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text

import hmac
from fastapi import Request
from app.core.security import ai_write_signature, decode_access_token
from app.db.database import get_db
from app.modules.auth.repository import UserRepository

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/v1/auth/login"
)


async def get_current_user(
    request: Request = None,
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
):
    # Step 1: Access token validate karo
    payload = decode_access_token(token)

    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Step 2: Token se user ID nikalo
    user_id = payload.get("sub")

    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Step 3: User ID ka format validate karo
    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if user_id <= 0:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Step 4: Database se user fetch karo
    repository = UserRepository(db)
    user = await repository.get_by_id(user_id)

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Step 5: Inactive user ko access mat do
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Inactive user",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token_version = payload.get("token_version")
    if(
        not isinstance(token_version,int)
        or token_version != user.token_version
        or not await repository.has_active_session(user_id, payload["sid"])
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Or Revoked Access Token",
            headers={"WWW-Authenticate":"Bearer"}
        )

    if request is not None:
        request.state.session_family_id = payload["sid"]

    if isinstance(db, AsyncSession) and db.get_bind().dialect.name == "postgresql":
        source = "api"
        if request is not None:
            signature = request.headers.get("X-CRM-Tool", "")
            expected = ai_write_signature(token, request.method, request.url.path)
            if hmac.compare_digest(signature.encode(), expected.encode()):
                source = "ai"
        await db.execute(text("SELECT set_config('crm.actor_id', :actor, true), set_config('crm.source', :source, true)"),
                         {"actor": str(user.id), "source": source})
    return user

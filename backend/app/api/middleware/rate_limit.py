from collections import OrderedDict
from math import ceil
from time import monotonic

from fastapi import HTTPException, Request, status
from sqlalchemy import text
from hashlib import sha256
from app.core.config import settings
from app.db.database import engine


# This fixed window is local to each API worker.
LOGIN_ATTEMPTS = 10
LOGIN_WINDOW_SECONDS = 60
MAX_TRACKED_CLIENTS = 10_000
_login_windows: OrderedDict[str, tuple[float, int]] = OrderedDict()


async def shared_limit(request: Request | None, action: str, maximum: int, *, principal: str | None = None) -> None:
    client = principal or (request.client.host if request and request.client else "unknown")
    bucket = action + ":" + sha256(client.encode()).hexdigest()
    async with engine.begin() as db:
        row = (await db.execute(text("""
            INSERT INTO request_limits (bucket, window_id, attempts)
            VALUES (:bucket, floor(extract(epoch FROM now()) / 60)::bigint, 1)
            ON CONFLICT (bucket) DO UPDATE SET
                attempts = CASE WHEN request_limits.window_id = excluded.window_id
                    THEN least(request_limits.attempts + 1, :maximum + 1) ELSE 1 END,
                window_id = excluded.window_id
            RETURNING attempts, 60 - mod(floor(extract(epoch FROM now()))::bigint, 60)
        """),
        {"bucket": bucket, "maximum": maximum})).one()
        await db.execute(text("DELETE FROM request_limits WHERE window_id < floor(extract(epoch FROM now()) / 60) - 2"))
    if row[0] > maximum:
        raise HTTPException(429, "Too many requests", headers={"Retry-After": str(row[1])})


async def limit_chat(request: Request):
    if settings.APP_ENV == "production":
        await shared_limit(request, "chat", 20)


async def limit_signup(request: Request):
    if settings.APP_ENV == "production":
        await shared_limit(request, "signup", 5)


async def limit_login_attempts(request: Request) -> None:
    if settings.APP_ENV == "production":
        await shared_limit(request, "login", LOGIN_ATTEMPTS)
        return
    client = request.client.host if request.client else "unknown"
    now = monotonic()

    while _login_windows:
        first_client = next(iter(_login_windows))
        expires_at, _ = _login_windows[first_client]
        if expires_at > now:
            break
        _login_windows.popitem(last=False)

    window = _login_windows.get(client)
    if window is None:
        if len(_login_windows) < MAX_TRACKED_CLIENTS:
            _login_windows[client] = (now + LOGIN_WINDOW_SECONDS, 1)
            return
        retry_at = next(iter(_login_windows.values()))[0]
    else:
        retry_at, attempts = window
        if attempts < LOGIN_ATTEMPTS:
            _login_windows[client] = (retry_at, attempts + 1)
            return

    raise HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Too many login attempts. Try again later.",
        headers={"Retry-After": str(ceil(retry_at - now))},
    )

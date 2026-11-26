"""Bound HTTP request bodies before multipart parsing can spool large uploads."""

from fastapi import HTTPException
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.exceptions import create_error_response


class RequestSizeMiddleware:
    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        received = 0

        async def receive_limited() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise HTTPException(413, "Request body is too large")
            return message

        try:
            content_length = int(Headers(scope=scope).get("content-length", "0"))
        except ValueError:
            content_length = 0
        if content_length > self.max_bytes:
            response = create_error_response(
                413, "HTTP_413", "Request body is too large",
                scope.get("state", {}).get("request_id", "-"),
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive_limited, send)

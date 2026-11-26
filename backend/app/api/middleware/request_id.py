
"""Middleware for assigning a unique ID to each HTTP request."""

from contextvars import ContextVar
from uuid import uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send

request_id_var: ContextVar[str] = ContextVar(
    "request_id",
    default="-",
)


class RequestIDMiddleware:
    """Attach a request ID to each HTTP request and response."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = str(uuid4())
        scope.setdefault("state",{})["request_id"] = request_id
        token = request_id_var.set(request_id)
        api_request = scope["path"].startswith("/api/v1/")

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = [
                    (name,value)
                    for name,value in message.get("headers",[])
                    if name.lower() != b"x-request-id"
                    and not (api_request and name.lower() == b"cache-control")
                ]
                headers.append(
                    (b"x-request-id", request_id.encode("ascii"))
                )
                if api_request:
                    headers.append((b"cache-control", b"no-store"))
                message = {**message, "headers": headers}

            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            request_id_var.reset(token)

"""Measure HTTP request duration and log the matched route."""

import logging
from time import perf_counter

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)
RESPONSE_TIME_HEADER = "X-Response-Time-Ms"


def elapsed_ms(started_at: float) -> float:
    return (perf_counter() - started_at) * 1000


class RequestTimingMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started_at = perf_counter()
        scope.setdefault("state", {})["request_started_at"] = started_at
        status_code = None

        async def send_with_timing(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = MutableHeaders(scope=message)
                headers[RESPONSE_TIME_HEADER] = f"{elapsed_ms(started_at):.3f}"
            await send(message)

        try:
            await self.app(scope, receive, send_with_timing)
        except Exception:
            if status_code is None:
                status_code = 500
            raise
        finally:
            logger.info(
                "HTTP request finished",
                extra={
                    "http_method": scope["method"],
                    "http_route": getattr(scope.get("route"), "path_format", None),
                    "http_status": status_code,
                    "duration_ms": round(elapsed_ms(started_at), 3),
                },
            )

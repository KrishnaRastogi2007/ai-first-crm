
"""Structured JSON logging for the application."""

import json
import logging
from datetime import datetime, timezone
from http import HTTPStatus

from app.api.middleware.request_id import request_id_var


class RequestIDFilter(logging.Filter):
    """Attach the current request ID to each log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class UvicornErrorFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.exc_info:
            record.msg = "ASGI server exception (%s)"
            record.args = (record.exc_info[0].__name__,)
            record.exc_info = None
            record.exc_text = None
        return True


class JSONFormatter(logging.Formatter):
    """Format log records as JSON."""

    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }

        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)

        for field in ("http_method", "http_route", "http_status", "duration_ms"):
            if hasattr(record, field):
                log_data[field] = getattr(record, field)

        return json.dumps(log_data, ensure_ascii=False)


class TerminalFormatter(logging.Formatter):
    """Show safe request summaries in the local development terminal."""

    def __init__(self, use_color: bool = False) -> None:
        super().__init__("%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S")
        self.use_color = use_color

    def format(self, record: logging.LogRecord) -> str:
        if not hasattr(record, "http_method"):
            return super().format(record)

        code = record.http_status
        try:
            status = f"{code} {HTTPStatus(code).phrase}" if code else "NO RESPONSE"
        except ValueError:
            status = str(code)
        if self.use_color:
            color = 31 if code is None or code >= 500 else 33 if code >= 400 else 32
            status = f"\x1b[{color}m{status}\x1b[0m"
        route = record.http_route or "[no matched route]"
        return (
            f"{self.formatTime(record, self.datefmt)}  {record.http_method:<7} {route}"
            f"  {status}  {record.duration_ms:.1f} ms  id={getattr(record, 'request_id', '-')}"
        )


def setup_logging(*, development: bool = False) -> None:
    """Configure readable local logs and structured deployment logs."""

    handler = logging.StreamHandler()
    formatter = TerminalFormatter(handler.stream.isatty()) if development else JSONFormatter()
    handler.setFormatter(formatter)
    handler.addFilter(RequestIDFilter())

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    logging.getLogger("uvicorn.error").addFilter(UvicornErrorFilter())
    # The application request log records the route template and request ID.
    logging.getLogger("uvicorn.access").disabled = True

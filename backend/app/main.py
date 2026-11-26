from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.middleware.request_id import RequestIDMiddleware
from app.api.middleware.request_size import RequestSizeMiddleware
from app.api.middleware.request_timing import RESPONSE_TIME_HEADER, RequestTimingMiddleware
from app.api.router import api_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import setup_logging
from app.health.router import router as health_router

setup_logging(development=settings.APP_ENV == "development")

app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
)

# Leave room for multipart headers around a 5 MiB recording.
app.add_middleware(RequestSizeMiddleware, max_bytes=6 * 1024 * 1024)
if settings.CORS_ALLOWED_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ALLOWED_ORIGINS,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "If-Match"],
        expose_headers=["Retry-After", "X-Request-ID", RESPONSE_TIME_HEADER],
    )
app.add_middleware(RequestTimingMiddleware)
app.add_middleware(RequestIDMiddleware)
register_exception_handlers(app)

app.include_router(api_router, prefix="/api/v1")
app.include_router(health_router)


@app.get("/")
def root():
    return {
        "app": settings.APP_NAME,
        "environment": settings.APP_ENV,
    }
# npm.cmd run dev

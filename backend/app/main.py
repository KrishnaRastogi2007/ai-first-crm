import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.middleware.request_id import RequestIDMiddleware
from app.api.middleware.request_size import RequestSizeMiddleware
from app.api.middleware.request_timing import RESPONSE_TIME_HEADER, RequestTimingMiddleware
from app.api.v2.whatsapp import router as whatsapp_router
from app.api.router import api_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import setup_logging
from app.health.router import router as health_router
from app.integrations.mail import mail_is_configured
from app.workers.tasks import run as run_mail_worker
from app.workers.chat_retention import purge_expired_chats
from app.workers.voice_retention import purge_expired_voice_data

setup_logging(development=settings.APP_ENV == "development")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    workers = [asyncio.create_task(purge_expired_voice_data()), asyncio.create_task(purge_expired_chats())]
    if settings.MAIL_WORKER_IN_API and mail_is_configured():
        workers.append(asyncio.create_task(run_mail_worker()))
    try:
        yield
    finally:
        for worker in workers:
            worker.cancel()
        for worker in workers:
            with suppress(asyncio.CancelledError):
                await worker


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    lifespan=lifespan,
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
app.include_router(whatsapp_router)


@app.get("/")
def root():
    return {
        "app": settings.APP_NAME,
        "environment": settings.APP_ENV,
    }
# npm.cmd run dev
# uvicorn app.main:app --reload

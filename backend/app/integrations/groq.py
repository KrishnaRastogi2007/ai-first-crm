from groq import AsyncGroq
from langchain_groq import ChatGroq

from app.core.config import settings


class LLMConfigurationError(RuntimeError):
    """Raised when Groq credentials are unavailable."""


def api_key() -> str:
    if not settings.GROQ_API_KEY:
        raise LLMConfigurationError("The AI provider is not configured.")
    return settings.GROQ_API_KEY


def chat_model(*, model: str = "", max_retries: int | None = None) -> ChatGroq:
    model = model.strip() or settings.GROQ_MODEL.strip()
    if not model:
        raise LLMConfigurationError("Set GROQ_MODEL before using Groq chat.")
    return ChatGroq(api_key=api_key(), model=model,
                    timeout=settings.GROQ_TIMEOUT_SECONDS,
                    max_retries=settings.GROQ_MAX_RETRIES if max_retries is None else max_retries)


def audio_client() -> AsyncGroq:
    return AsyncGroq(api_key=api_key(), timeout=settings.GROQ_TIMEOUT_SECONDS,
                     max_retries=settings.GROQ_MAX_RETRIES)

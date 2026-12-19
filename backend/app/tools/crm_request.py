"""Authenticated transport shared by CRM agent tools; no business rules live here."""
import httpx
from langchain_core.runnables import RunnableConfig

from app.core.config import settings
from app.modules.interaction.location import LOCATION_FIELDS


def _without_location(value):
    """Keep precise visit locations out of agent prompts and chat history."""
    if isinstance(value, dict):
        return {
            key: _without_location(item)
            for key, item in value.items() if key not in LOCATION_FIELDS
        }
    if isinstance(value, list):
        return [_without_location(item) for item in value]
    return value


async def crm_request(config: RunnableConfig, method: str, path: str, **kwargs) -> dict:
    token = config.get("configurable", {}).get("__crm_access_token")
    if not isinstance(token, str) or not token.strip():
        return {"error": "Authentication required"}
    url = settings.API_BASE_URL.rstrip("/") + "/api/v1/" + path
    if settings.APP_ENV == "production" and not url.startswith("https://"):
        return {"error": "Production CRM requests require HTTPS"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10, connect=3),
                                     follow_redirects=False) as client:
            headers = {"Authorization": f"Bearer {token.strip()}"}
            key = config.get("configurable", {}).get("idempotency_key")
            if method == "POST" and key:
                headers["Idempotency-Key"] = key
            response = await client.request(method, url, headers=headers, **kwargs)
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict):
            return {"error": "Unexpected CRM response"}
        return _without_location(result)
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        message = {
            401: "Session expired. Sign in again.",
            403: "This action is outside your permissions.",
            404: "No accessible record was found.",
            409: "CRM state changed or this request key was already used.",
            422: "Check the record ID, required fields and date format.",
            429: "Too many requests. Wait before trying again.",
        }.get(status, "CRM request was rejected")
        return {"error": message, "status": status}
    except (httpx.RequestError, ValueError):
        return {"error": "CRM response unavailable"}


def tool_result(result: dict) -> dict:
    """Expose one predictable result envelope to the model."""
    if "error" in result:
        return {"success": False, **result}
    return {"success": True, "data": result}

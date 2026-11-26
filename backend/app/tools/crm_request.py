import httpx
from urllib.parse import urlsplit
from app.core.security import ai_write_signature
from langchain_core.runnables import RunnableConfig

from app.core.config import settings


async def crm_request(config: RunnableConfig, method: str, path: str, **kwargs) -> dict:
    token = config.get("configurable", {}).get("access_token")
    if not token:
        return {"error": "Authentication required"}
    url = settings.API_BASE_URL.rstrip("/") + "/api/v1/" + path
    if settings.APP_ENV == "production" and not url.startswith("https://"):
        return {"error": "Production CRM requests require HTTPS"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10, connect=3),
                                     follow_redirects=False) as client:
            headers = {"Authorization": f"Bearer {token}"}
            key = config.get("configurable", {}).get("idempotency_key")
            if method == "POST":
                headers["X-CRM-Tool"] = ai_write_signature(token, method, urlsplit(url).path)
            if method == "POST" and key:
                headers["Idempotency-Key"] = key
            response = await client.request(method, url, headers=headers, **kwargs)
        response.raise_for_status()
        result = response.json()
        if not isinstance(result, dict):
            return {"error": "Unexpected CRM response"}
        return result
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

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import settings
from app.modules.communication import providers


@pytest.mark.asyncio
async def test_meta_cloud_payload_and_ambiguous_failure(monkeypatch):
    monkeypatch.setattr(settings, "META_WHATSAPP_TOKEN", SecretStr("test-token"))
    monkeypatch.setattr(settings, "META_PHONE_NUMBER_ID", "12345")
    monkeypatch.setattr(settings, "META_API_VERSION", "v21.0")
    original_client = httpx.AsyncClient
    import json

    def handle(request):
        assert str(request.url) == "https://graph.facebook.com/v21.0/12345/messages"
        assert request.headers["Authorization"] == "Bearer test-token"
        assert json.loads(request.content) == {"messaging_product": "whatsapp", "recipient_type": "individual",
            "to": "919876543210", "type": "text", "text": {"preview_url": True, "body": "Hello"},
            "biz_opaque_callback_data": "reference"}
        return httpx.Response(200, json={"messages": [{"id": "wamid.example"}]})

    monkeypatch.setattr(providers.httpx, "AsyncClient", lambda **kwargs: original_client(transport=httpx.MockTransport(handle), **kwargs))
    provider = providers.MetaCloudProvider()
    assert await provider.send("+919876543210", "Hello", "reference") == {"event": "submitted", "external_message_id": "wamid.example"}

    def timeout(request):
        raise httpx.ReadTimeout("simulated timeout", request=request)

    monkeypatch.setattr(providers.httpx, "AsyncClient", lambda **kwargs: original_client(transport=httpx.MockTransport(timeout), **kwargs))
    assert await provider.send("+919876543210", "Hello", "reference") == {"event": "dispatch_unknown"}

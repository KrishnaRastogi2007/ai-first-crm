import json
from unittest.mock import patch

import httpx
import pytest
from pydantic import SecretStr

from app.integrations import mail


@pytest.mark.asyncio
async def test_brevo_sends_transactional_email(monkeypatch):
    monkeypatch.setattr(mail.settings, "BREVO_API_KEY", SecretStr("test-key"))
    monkeypatch.setattr(mail.settings, "MAIL_FROM", "sender@example.org")
    real_client = httpx.AsyncClient
    calls = []

    def handler(request):
        assert request.url == "https://api.brevo.com/v3/smtp/email"
        assert request.headers["api-key"] == "test-key"
        calls.append(json.loads(request.content))
        return httpx.Response(201, json={"messageId": "test-message"})

    transport = httpx.MockTransport(handler)
    with patch.object(mail.httpx, "AsyncClient", side_effect=lambda **kwargs: real_client(transport=transport, **kwargs)):
        assert mail.mail_is_configured()
        await mail.send_mail("recipient@example.org", "Reset password", "Test reset link")

    assert calls == [{
        "sender": {"email": "sender@example.org", "name": mail.settings.APP_NAME},
        "to": [{"email": "recipient@example.org"}],
        "subject": "Reset password",
        "textContent": "Test reset link",
    }]

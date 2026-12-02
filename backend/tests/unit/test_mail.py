import asyncio
import json
from unittest.mock import patch

import httpx
import pytest
from pydantic import SecretStr

from app.integrations import mail
from app import main


@pytest.mark.asyncio
@pytest.mark.parametrize(("enabled", "configured"), [(True, True), (False, True), (True, False)])
async def test_api_runs_mail_worker_only_when_enabled_and_configured(monkeypatch, enabled, configured):
    started = asyncio.Event()
    stopped = asyncio.Event()

    async def mail_worker():
        started.set()
        try:
            await asyncio.Future()
        finally:
            stopped.set()

    monkeypatch.setattr(main.settings, "MAIL_WORKER_IN_API", enabled)
    monkeypatch.setattr(main, "mail_is_configured", lambda: configured)
    monkeypatch.setattr(main, "run_mail_worker", mail_worker)
    monkeypatch.setattr(main, "purge_expired_voice_data", lambda: asyncio.sleep(0))

    async with main.lifespan(main.app):
        await asyncio.sleep(0)
        assert started.is_set() == (enabled and configured)

    assert stopped.is_set() == (enabled and configured)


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

import logging

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


def mail_is_configured() -> bool:
    return bool(settings.MAIL_FROM.strip() and settings.BREVO_API_KEY.get_secret_value().strip())


async def send_mail(recipient: str, subject: str, body: str) -> str:
    if not mail_is_configured():
        raise RuntimeError("Configure BREVO_API_KEY and MAIL_FROM")

    api_key = settings.BREVO_API_KEY.get_secret_value().strip()
    async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
        response = await client.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={"api-key": api_key, "Accept": "application/json"},
            json={
                "sender": {"email": settings.MAIL_FROM.strip(), "name": settings.APP_NAME},
                "to": [{"email": recipient}],
                "subject": subject,
                "textContent": body,
            },
        )
        logger.log(
            logging.INFO if response.is_success else logging.WARNING,
            "Brevo API status: %s",
            response.status_code,
        )
        response.raise_for_status()
        receipt = response.json()
        message_id = receipt.get("messageId") if isinstance(receipt, dict) else None
        if not isinstance(message_id, str) or not message_id.strip():
            raise ValueError("Brevo response missing messageId")
        return message_id.strip().strip("<>")

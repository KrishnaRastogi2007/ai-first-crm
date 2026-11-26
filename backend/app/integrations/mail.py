import asyncio
import smtplib
import ssl
from email.message import EmailMessage

from app.core.config import settings


async def send_mail(recipient: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"] = settings.MAIL_FROM
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)

    def deliver():
        with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT,
                              context=ssl.create_default_context(), timeout=15) as smtp:
            if settings.SMTP_USERNAME:
                smtp.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            smtp.send_message(message)

    await asyncio.to_thread(deliver)

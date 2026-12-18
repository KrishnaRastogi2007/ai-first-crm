"""Transport strategies for WhatsApp messages."""
from abc import ABC, abstractmethod
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException

from app.core.config import settings
from app.modules.communication.templates import normalize_phone


class BaseWhatsAppProvider(ABC):
    @abstractmethod
    async def send(self, phone: str, message: str, reference: str) -> dict:
        """Return the transport result; never retry an ambiguous send."""


class WaLinkProvider(BaseWhatsAppProvider):
    def link(self, phone: str, message: str) -> str:
        return "https://wa.me/" + normalize_phone(phone)[1:] + "?" + urlencode({"text": message})

    async def send(self, phone: str, message: str, reference: str) -> dict:
        return {"url": self.link(phone, message), "event": "click_to_chat_requested"}


class MetaCloudProvider(BaseWhatsAppProvider):
    @staticmethod
    def ready() -> bool:
        return bool(settings.META_WHATSAPP_TOKEN.get_secret_value() and
                    settings.META_PHONE_NUMBER_ID and settings.META_PHONE_NUMBER_ID.isdigit())

    async def send(self, phone: str, message: str, reference: str) -> dict:
        if not self.ready():
            raise HTTPException(503, "Meta WhatsApp credentials are missing or invalid.")
        url = f"https://graph.facebook.com/{settings.META_API_VERSION}/{settings.META_PHONE_NUMBER_ID}/messages"
        payload = {"messaging_product": "whatsapp", "recipient_type": "individual",
                   "to": normalize_phone(phone)[1:], "type": "text",
                   "text": {"preview_url": True, "body": message},
                   "biz_opaque_callback_data": reference}
        try:
            async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
                response = await client.post(url, json=payload, headers={
                    "Authorization": "Bearer " + settings.META_WHATSAPP_TOKEN.get_secret_value()})
            if 400 <= response.status_code < 500:
                return {"event": "failed"}
            response.raise_for_status()
            message_id = response.json()["messages"][0]["id"]
            if not isinstance(message_id, str) or not 0 < len(message_id) <= 128:
                return {"event": "dispatch_unknown"}
            return {"event": "submitted", "external_message_id": message_id}
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            return {"event": "dispatch_unknown"}

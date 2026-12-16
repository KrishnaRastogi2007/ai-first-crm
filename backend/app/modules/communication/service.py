"""Business rules for communication."""

import hmac
import json
from hashlib import sha256
from urllib.parse import urlencode

from fastapi import HTTPException

from app.api.middleware.rate_limit import shared_limit
from app.core.config import settings
from app.modules.communication.drafting import generate_draft
from app.modules.communication.repository import WhatsAppRepository
from app.modules.communication.schemas import EditTemplate, OpenChat, OpenDraft, Template
from app.modules.communication.templates import normalize_phone, render


GLOBAL_HCP_ROLES = {'admin', 'sales_manager'}


class WhatsAppService:
    def __init__(self, repository: WhatsAppRepository):
        self.repository = repository

    async def brochures(self):
        return await self.repository.brochures()

    async def append_brochure(self, message, product_id, version):
        if product_id is None and version is None:
            return message
        product = await self.repository.brochure(product_id)
        if product is None or product["version"] != version:
            raise HTTPException(409, "Brochure changed or unavailable. Reload and select again.")
        return f"{message}\n\n{product['name']} brochure: {product['brochure_url']}"

    async def confirm(self, hcp_id, activity_id, data, user):
        if not data.sent and data.create_followup:
            raise HTTPException(422, "Only a sent message can create a follow-up.")
        recipient = await self.repository.get_recipient(user.id, hcp_id, all_hcps=user.role in GLOBAL_HCP_ROLES, lock=True)
        activity = await self.repository.lock_activity(hcp_id, user.id, activity_id) if recipient else None
        if activity is None:
            raise HTTPException(404, "WhatsApp activity unavailable")
        event = "sent_with_followup" if data.create_followup else ("sent" if data.sent else "abandoned")
        if activity.event == event:
            return {"event": event}
        if activity.event != "click_to_chat_requested":
            raise HTTPException(409, "This message already has a different confirmation.")
        if data.sent:
            await self.repository.record_sent(hcp_id, user.id, activity_id, data.create_followup)
        await self.repository.audit_change(user.id, "communication_activities", activity.id, "UPDATE",
                                          {"event": activity.event}, {"event": event})
        activity.event = event
        await self.repository.commit()
        return {"event": event}

    async def templates(self, user):
        return await self.repository.list_templates(user.role == "admin")

    async def create(self, data: Template, user):
        key = await self.repository.insert_template(data.model_dump())
        await self.repository.audit_change(
            user.id,
            "whatsapp_templates",
            key,
            "INSERT",
            {},
            {"name": data.name, "version": 1},
        )
        await self.repository.commit()
        return {"id": key}

    async def update(self, key, data: EditTemplate, user):
        version = await self.repository.update_template(
            {**data.model_dump(), "key": key}
        )
        if version is None:
            raise HTTPException(409, "Refresh the template list before editing")
        await self.repository.audit_change(
            user.id,
            "whatsapp_templates",
            key,
            "UPDATE",
            {"version": data.version},
            {"version": version},
        )
        await self.repository.commit()
        return {"version": version}

    async def prepare(self, user, hcp_id, template_id):
        row = await self.repository.get_chat_context(
            {
                "hcp": hcp_id,
                "template": template_id,
                "all_hcps": user.role in GLOBAL_HCP_ROLES,
                "actor": user.id,
            }
        )
        if row is None:
            raise HTTPException(404, "Assigned HCP or active template unavailable")
        return render({**row, "rep_name": user.name}), row["version"]

    async def activities(self, hcp_id, user):
        return await self.repository.list_activities(
            {"hcp": hcp_id, "actor": user.id, "all_hcps": user.role in GLOBAL_HCP_ROLES}
        )

    async def preview(self, hcp_id, template_id, user, product_id=None, product_version=None):
        (phone, message, fingerprint), _ = await self.prepare(user, hcp_id, template_id)
        message = await self.append_brochure(message, product_id, product_version)
        if product_id:
            fingerprint = sha256(f"{fingerprint}:{product_id}:{message}".encode()).hexdigest()
        return {"phone": phone, "message": message, "fingerprint": fingerprint}

    async def _recipient(self, hcp_id, user, *, lock=False):
        row = await self.repository.get_recipient(
            user.id, hcp_id, all_hcps=user.role in GLOBAL_HCP_ROLES, lock=lock,
        )
        if row is None:
            raise HTTPException(404, "Assigned HCP unavailable")
        phone = normalize_phone(row["phone"])
        payload = json.dumps([user.id, hcp_id, phone, row["assigned_to"], row["name"]])
        token = hmac.new(
            settings.JWT_SECRET_KEY.encode(),
            b"whatsapp-recipient:v1:" + payload.encode(),
            sha256,
        ).hexdigest()
        return row["name"], phone, token

    async def draft(self, hcp_id, user):
        if not settings.WHATSAPP_AI_ENABLED:
            raise HTTPException(404, "AI drafting is disabled")
        name, phone, token = await self._recipient(hcp_id, user)
        interaction = await self.repository.latest_interaction(
            hcp_id, None if user.role in GLOBAL_HCP_ROLES else user.id,
        )
        if interaction is None:
            raise HTTPException(422, "Log an interaction before drafting a follow-up.")
        context = {
            "summary": (interaction["meeting_summary"] or "")[:1400].strip(),
            "outcomes": (interaction["outcomes"] or "")[:500].strip(),
            "products": [item["name"] for item in (interaction["discussed_products"] or [])[:10]],
        }
        if not any(context.values()):
            raise HTTPException(422, "Add an outcome, discussed product or meeting summary first.")
        await self.repository.commit()  # Release the database connection before calling Groq.
        await shared_limit(None, "whatsapp_draft_user", settings.WHATSAPP_AI_USER_RPM, principal=str(user.id))
        await shared_limit(None, "whatsapp_draft_global", settings.WHATSAPP_AI_GLOBAL_RPM, principal="all")
        body = await generate_draft(context)
        _, current_phone, current_token = await self._recipient(hcp_id, user)
        if not hmac.compare_digest(token, current_token):
            raise HTTPException(409, "Recipient changed. Generate a fresh draft.")
        return {"phone": current_phone, "message": f"Hi {name},\n\n{body}\n\n{user.name}",
                "recipient_token": token}

    async def open_draft(self, hcp_id, data: OpenDraft, user):
        if not settings.WHATSAPP_AI_ENABLED:
            raise HTTPException(404, "AI drafting is disabled")
        _, phone, token = await self._recipient(hcp_id, user, lock=True)
        if not hmac.compare_digest(token, data.recipient_token):
            raise HTTPException(409, "Recipient changed. Generate a fresh draft.")
        message = await self.append_brochure(data.message, data.product_id, data.product_version)
        fingerprint = sha256(json.dumps([token, message], ensure_ascii=False).encode()).hexdigest()
        return await self._record_open(
            hcp_id, user, phone, message, data.request_id,
            fingerprint, template_id=None, version=None,
        )

    async def open_chat(self, hcp_id, data: OpenChat, user):
        (phone, message, fingerprint), version = await self.prepare(
            user, hcp_id, data.template_id
        )
        message = await self.append_brochure(message, data.product_id, data.product_version)
        if data.product_id:
            fingerprint = sha256(f"{fingerprint}:{data.product_id}:{message}".encode()).hexdigest()
        if fingerprint != data.fingerprint:
            raise HTTPException(409, "Recipient or template changed. Preview again.")
        return await self._record_open(
            hcp_id, user, phone, message, data.request_id, fingerprint,
            template_id=data.template_id, version=version,
        )

    async def _record_open(self, hcp_id, user, phone, message, request_id, fingerprint,
                           *, template_id, version):
        params = {
            "hcp": hcp_id,
            "actor": user.id,
            "template": template_id,
            "version": version,
            "request": request_id,
            "fingerprint": fingerprint,
        }
        key = await self.repository.insert_activity(params)
        if key:
            await self.repository.audit_change(
                user.id,
                "communication_activities",
                key,
                "INSERT",
                {},
                {"event": "click_to_chat_requested", "hcp_id": hcp_id,
                 "source_message": "ai_draft" if template_id is None else "template"},
            )
        else:
            key = await self.repository.find_existing_activity(params)
            if key is None:
                raise HTTPException(409, "Request ID already used")
        await self.repository.commit()
        return {
            "url": "https://wa.me/" + phone[1:] + "?" + urlencode({"text": message}),
            "activity_id": key,
        }

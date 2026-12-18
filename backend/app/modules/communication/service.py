"""Business rules for communication."""

import hmac
import json
from datetime import timezone
from hashlib import sha256
from urllib.parse import urlencode

from fastapi import HTTPException

from app.api.middleware.rate_limit import shared_limit
from app.core.config import settings
from app.modules.communication.drafting import GREETINGS, draft_languages, generate_draft
from app.modules.communication.privacy import followup_topics
from app.modules.communication.repository import WhatsAppRepository
from app.modules.communication.schemas import EditTemplate, OpenChat, OpenDraft, Template
from app.modules.communication.templates import normalize_phone, render, used_fields


GLOBAL_HCP_ROLES = {'admin', 'sales_manager'}


class WhatsAppService:
    def __init__(self, repository: WhatsAppRepository):
        self.repository = repository

    async def brochures(self):
        return await self.repository.brochures()

    async def selected_brochure(self, product_id, version):
        if product_id is None and version is None:
            return None
        product = await self.repository.brochure(product_id)
        if product is None or product["version"] != version:
            raise HTTPException(409, "Brochure changed or unavailable. Reload and select again.")
        return product

    async def append_brochure(self, message, product_id, version):
        product = await self.selected_brochure(product_id, version)
        return f"{message}\n\n{product['name']} brochure: {product['brochure_url']}" if product else message

    async def approved_names(self, interaction):
        if not interaction or not interaction["discussed_products"]:
            return []
        ids = list(dict.fromkeys(item["id"] for item in interaction["discussed_products"][:10]))
        return await self.repository.approved_product_names(ids)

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

    async def delete(self, key, version, user):
        deleted = await self.repository.delete_template(key, version)
        if deleted is None:
            raise HTTPException(409, "Template changed or already deleted. Refresh the list.")
        await self.repository.audit_change(
            user.id, "whatsapp_templates", key, "DELETE", {"deleted": False}, {"deleted": True},
        )
        await self.repository.commit()

    async def prepare(self, user, hcp_id, template_id, product_id=None, product_version=None):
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
        context = {**row, "rep_name": user.name}
        fields = used_fields(row["body"])
        owner_id = None if user.role in GLOBAL_HCP_ROLES else user.id
        product = await self.selected_brochure(product_id, product_version)
        if product:
            context.update(product_name=product["name"], brochure_url=product["brochure_url"])
        if fields & {"last_interaction_date", "discussed_products"}:
            interaction = await self.repository.latest_interaction(hcp_id, owner_id)
            if interaction:
                context["last_interaction_date"] = interaction["interaction_date"].astimezone(timezone.utc).date().isoformat()
                if "discussed_products" in fields:
                    context["discussed_products"] = ", ".join(await self.approved_names(interaction))
        if "next_followup_date" in fields:
            due = await self.repository.next_followup(hcp_id, owner_id)
            if due:
                context["next_followup_date"] = due.astimezone(timezone.utc).date().isoformat()
        phone, message, fingerprint = render(context)
        if product:
            if "brochure_url" not in fields:
                message += f"\n\n{product['name']} brochure: {product['brochure_url']}"
            fingerprint = sha256(f"{fingerprint}:{product_id}:{message}".encode()).hexdigest()
        return (phone, message, fingerprint), row["version"]

    async def activities(self, hcp_id, user):
        return await self.repository.list_activities(
            {"hcp": hcp_id, "actor": user.id, "all_hcps": user.role in GLOBAL_HCP_ROLES}
        )

    async def preview(self, hcp_id, template_id, user, product_id=None, product_version=None):
        (phone, message, fingerprint), _ = await self.prepare(user, hcp_id, template_id, product_id, product_version)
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

    async def draft_sources(self, hcp_id, user):
        await self._recipient(hcp_id, user)
        return await self.repository.draft_sources(
            hcp_id, None if user.role in GLOBAL_HCP_ROLES else user.id,
        )

    async def draft(self, hcp_id, user, language=None, *, detailed_context=False,
                    product_id=None, product_version=None, interaction_id=None):
        if not settings.WHATSAPP_AI_ENABLED:
            raise HTTPException(404, "AI drafting is disabled")
        language = language or settings.WHATSAPP_AI_LANGUAGE
        if language not in draft_languages():
            raise HTTPException(422, "Select a supported draft language.")
        _, _, token = await self._recipient(hcp_id, user)
        await self.repository.commit()
        await shared_limit(None, "whatsapp_draft_user", settings.WHATSAPP_AI_USER_RPM, principal=str(user.id))
        await shared_limit(None, "whatsapp_draft_global", settings.WHATSAPP_AI_GLOBAL_RPM, principal="all")
        name, _, latest_token = await self._recipient(hcp_id, user, lock=True)
        if not hmac.compare_digest(token, latest_token):
            raise HTTPException(409, "Recipient changed. Generate a fresh draft.")
        interaction = await self.repository.latest_interaction(
            hcp_id, None if user.role in GLOBAL_HCP_ROLES else user.id, interaction_id,
        )
        if interaction_id is not None and interaction is None:
            raise HTTPException(404, "Selected interaction is no longer available.")
        summary = (interaction["meeting_summary"] or "") if interaction else ""
        outcomes = (interaction["outcomes"] or "") if interaction else ""
        notes = (interaction["notes"] or "") if interaction else ""
        transcript = await self.repository.consented_transcript(
            hcp_id, interaction["id"], user.id,
        ) if detailed_context and interaction else None
        product = await self.selected_brochure(product_id, product_version)
        names = await self.approved_names(interaction)
        if product and product["name"] not in names:
            names.append(product["name"])
        context = {
            "has_prior_interaction": interaction is not None,
            "topics": followup_topics(summary, f"{outcomes}\n{notes}" if interaction else ""),
            "products": names,
        }
        if detailed_context:
            context.update({
                "hcp_name": name,
                "summary": summary[:6000],
                "outcomes": outcomes[:3000],
                "notes": notes[:3000],
            })
            if transcript:
                context["voice_transcript"] = transcript[:8000]
            await self.repository.audit_change(
                user.id, "interactions" if interaction else "hcps",
                interaction["id"] if interaction else hcp_id, "READ", {},
                {"event": "whatsapp_ai_context_requested", "hcp_id": hcp_id,
                 "language": language, "voice_transcript_included": bool(transcript)},
            )
        await self.repository.commit()  # Release the database connection before calling Groq.
        body = await generate_draft(context, language)
        _, current_phone, current_token = await self._recipient(hcp_id, user)
        if not hmac.compare_digest(token, current_token):
            raise HTTPException(409, "Recipient changed. Generate a fresh draft.")
        greeting = GREETINGS.get(language)
        salutation = f"{greeting} {name}" if greeting else name
        return {"phone": current_phone, "message": f"{salutation},\n\n{body}\n\n{user.name}",
                "recipient_token": token, "voice_transcript_included": bool(transcript),
                "has_prior_interaction": interaction is not None,
                "interaction_id": interaction["id"] if interaction else None,
                "context_fields": [
                    field for field in ("hcp_name", "summary", "outcomes", "notes", "voice_transcript", "products")
                    if context.get(field)
                ]}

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
            user, hcp_id, data.template_id, data.product_id, data.product_version
        )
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

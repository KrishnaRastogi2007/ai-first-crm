"""Business rules for communication."""

import asyncio
import hmac
import json
from datetime import timezone
from hashlib import sha256
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import HTTPException

from app.api.middleware.rate_limit import shared_limit
from app.core.config import settings
from app.modules.communication.drafting import GREETINGS, draft_languages, generate_draft
from app.modules.communication.privacy import followup_topics
from app.modules.communication.providers import MetaCloudProvider, WaLinkProvider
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
        if activity is None or activity.provider_used != "wa_link":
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
        return await self._render_context(user, hcp_id, row, product_id, product_version)

    async def _render_context(self, user, hcp_id, row, product_id=None, product_version=None):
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
            "topics": followup_topics(summary, f"{outcomes}\n{notes}") if interaction else ["initial introduction"],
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
        first_line, separator, remaining = body.partition("\n")
        if greeting and separator and first_line.strip(" ,.!:，。！：").casefold() in {
            greeting.casefold(), salutation.casefold(),
        } and remaining.strip():
            body = remaining.strip()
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
            "url": WaLinkProvider().link(phone, message),
            "activity_id": key,
        }

    def config(self):
        return {"mode": settings.WHATSAPP_PROVIDER, "max_batch_size": 50,
                "bulk_enabled": settings.WHATSAPP_BULK_ENABLED,
                "ready": settings.WHATSAPP_PROVIDER == "wa_link" or MetaCloudProvider.ready()}

    async def bulk_prepare(self, data, user):
        if not settings.WHATSAPP_BULK_ENABLED:
            raise HTTPException(403, "Bulk WhatsApp is disabled.")
        mode = settings.WHATSAPP_PROVIDER
        language = data.language or settings.WHATSAPP_AI_LANGUAGE
        if language not in draft_languages():
            raise HTTPException(422, "Select a supported language.")
        if mode == "meta_cloud" and not data.preview_only and not MetaCloudProvider.ready():
            raise HTTPException(503, "Meta WhatsApp credentials are missing or invalid.")
        batch_id = data.batch_id or uuid4()
        if not data.preview_only:
            await self.repository.lock_batch(batch_id)
        # Check every recipient before any activity is created or message dispatched.
        recipients = {}
        for hcp_id in sorted(data.hcp_ids):
            recipient = await self.repository.get_recipient(user.id, hcp_id,
                all_hcps=user.role in GLOBAL_HCP_ROLES, lock=True)
            if recipient is None:
                raise HTTPException(403, "One or more HCPs are outside your accessible scope.")
            recipients[hcp_id] = recipient
        product_version = data.product_version
        if data.product_id is not None:
            product = await self.repository.brochure(data.product_id)
            try:
                url = urlsplit(product["brochure_url"]) if product else None
                valid = url and url.scheme == "https" and url.hostname and not url.username and not url.password
            except ValueError:
                valid = False
            if not valid or (product_version is not None and product_version != product["version"]):
                raise HTTPException(422, "Select an approved product with a valid HTTPS brochure.")
            product_version = product["version"]
        prepared, skipped = [], []
        for hcp_id in data.hcp_ids:
            recipient = recipients[hcp_id]
            try:
                normalize_phone(recipient["phone"])
                if data.template_id is not None:
                    result, version = await self.prepare(user, hcp_id, data.template_id, data.product_id, product_version)
                else:
                    row = await self.repository.get_base_context(user.id, hcp_id, user.role in GLOBAL_HCP_ROLES)
                    result, version = await self._render_context(user, hcp_id,
                        {**row, "id": None, "version": None, "body": data.ai_base_draft}, data.product_id, product_version)
            except HTTPException as exc:
                if exc.status_code != 422:
                    raise
                skipped.append({"hcp_id": hcp_id, "name": recipient["name"], "reason": exc.detail})
                continue
            phone, message, fingerprint = result
            fingerprint = sha256(json.dumps([fingerprint, language, mode, str(batch_id), sorted(data.hcp_ids)]).encode()).hexdigest()
            prepared.append({"hcp_id": hcp_id, "name": recipient["name"], "phone": phone,
                             "message": message, "fingerprint": fingerprint, "version": version})
        if data.preview_only:
            await self.repository.commit()
            return {"batch_id": batch_id, "mode": mode, "items": prepared, "skipped_hcps": skipped,
                    "preview_token": self._bulk_preview_token(prepared, skipped)}
        if data.preview_token and not hmac.compare_digest(data.preview_token, self._bulk_preview_token(prepared, skipped)):
            raise HTTPException(409, "Recipients or message content changed. Preview the batch again.")
        existing = await self.repository.batch_activities(batch_id)
        if existing:
            fingerprints = {item["hcp_id"]: item["fingerprint"] for item in prepared}
            if len(existing) != len(prepared) or any(a.actor_id != user.id or a.provider_used != mode or
                fingerprints.get(a.hcp_id) != a.fingerprint for a in existing):
                raise HTTPException(409, "Batch already exists with different recipients or message content.")
            activities = {a.hcp_id: a for a in existing}
        else:
            activities = {}
            for item in prepared:
                activity = await self.repository.create_bulk_activity(actor_id=user.id, hcp_id=item["hcp_id"],
                    template_id=data.template_id, template_version=item["version"], request_id=uuid4(),
                    fingerprint=item["fingerprint"], batch_id=batch_id, provider_used=mode,
                    event="click_to_chat_requested" if mode == "wa_link" else "queued")
                activities[item["hcp_id"]] = activity
                await self.repository.audit_change(user.id, "communication_activities", activity.id, "INSERT", {},
                    {"event": activity.event, "hcp_id": item["hcp_id"], "batch_id": str(batch_id), "provider": mode})
        await self.repository.commit()
        if mode == "wa_link":
            provider = WaLinkProvider()
            for item in prepared:
                activity = activities[item["hcp_id"]]
                item.update(await provider.send(item["phone"], item["message"], str(activity.request_id)))
                item["event"] = activity.event
                item["activity_id"] = activity.id
        else:
            semaphore = asyncio.Semaphore(10)

            async def dispatch(item):
                item["activity_id"] = activities[item["hcp_id"]].id
                async with semaphore, self.repository.dispatch_session() as db:
                    service = WhatsAppService(WhatsAppRepository(db))
                    item["event"] = await service._dispatch_meta(item["activity_id"], item, user)

            await asyncio.gather(*(dispatch(item) for item in prepared))
        return {"batch_id": batch_id, "mode": mode, "items": prepared, "skipped_hcps": skipped}

    @staticmethod
    def _bulk_preview_token(prepared, skipped):
        content = json.dumps([[item["fingerprint"] for item in prepared], skipped], sort_keys=True, ensure_ascii=False)
        return hmac.new(settings.JWT_SECRET_KEY.encode(), content.encode(), sha256).hexdigest()

    async def _dispatch_meta(self, activity_id, item, user):
        # Recheck assignment and phone before claiming a durable send attempt.
        recipient = await self.repository.get_recipient(user.id, item["hcp_id"],
            all_hcps=user.role in GLOBAL_HCP_ROLES, lock=True)
        activity = await self.repository.lock_dispatch(activity_id)
        if activity.event != "queued":
            await self.repository.commit()
            return activity.event
        try:
            valid = recipient and normalize_phone(recipient["phone"]) == item["phone"]
        except HTTPException:
            valid = False
        if not valid:
            activity.event = "failed"
            await self.repository.audit_change(user.id, "communication_activities", activity.id, "UPDATE",
                {"event": "queued"}, {"event": "failed", "reason": "recipient_changed"})
            await self.repository.commit()
            return activity.event
        activity.event = "dispatching"
        await self.repository.commit()
        result = await MetaCloudProvider().send(item["phone"], item["message"], str(activity.request_id))
        activity = await self.repository.lock_dispatch(activity_id)
        if activity.event == "dispatching":
            activity.event = result["event"]
        if result.get("external_message_id") and activity.external_message_id is None:
            activity.external_message_id = result["external_message_id"]
        await self.repository.audit_change(user.id, "communication_activities", activity.id, "UPDATE", {},
            {"event": activity.event, "provider": "meta_cloud"})
        await self.repository.commit()
        return activity.event

    async def bulk_confirm(self, data, user):
        if not settings.WHATSAPP_BULK_ENABLED:
            raise HTTPException(403, "Bulk WhatsApp is disabled.")
        ids = set(data.activity_ids)
        # Acquire HCP locks before activity locks, matching individual confirmation.
        candidates = [a for a in await self.repository.batch_activities(data.batch_id) if a.id in ids]
        if len(candidates) != len(ids) or any(a.actor_id != user.id or a.provider_used != "wa_link" for a in candidates):
            raise HTTPException(403, "One or more activities are outside your batch scope.")
        for candidate in sorted(candidates, key=lambda a: a.hcp_id or 0):
            recipient = await self.repository.get_recipient(user.id, candidate.hcp_id,
                all_hcps=user.role in GLOBAL_HCP_ROLES, lock=True)
            if recipient is None:
                raise HTTPException(403, "One or more HCPs are outside your accessible scope.")
        activities = await self.repository.lock_bulk_activities(data.batch_id, user.id, ids)
        if len(activities) != len(ids) or any(a.provider_used != "wa_link" for a in activities):
            raise HTTPException(403, "One or more activities are outside your batch scope.")
        event = "sent_with_followup" if data.create_followup else "sent"
        for activity in activities:
            if activity.event == event:
                continue
            if activity.event != "click_to_chat_requested":
                raise HTTPException(409, "An activity already has a different confirmation.")
            await self.repository.record_sent(activity.hcp_id, user.id, activity.id, data.create_followup)
            await self.repository.audit_change(user.id, "communication_activities", activity.id, "UPDATE",
                {"event": activity.event}, {"event": event})
            activity.event = event
        await self.repository.commit()
        return {"confirmed": len(activities), "event": event}

    async def webhook_statuses(self, payload):
        ranks = {"queued": 0, "dispatching": 0, "dispatch_unknown": 0, "submitted": 0,
                 "sent": 1, "failed": 2, "delivered": 3, "read": 4}
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                if str(value.get("metadata", {}).get("phone_number_id")) != settings.META_PHONE_NUMBER_ID:
                    continue
                for status in value.get("statuses", []):
                    event, message_id = status.get("status"), status.get("id")
                    if event not in {"sent", "delivered", "read", "failed"} or not isinstance(message_id, str) or not 0 < len(message_id) <= 128:
                        continue
                    try:
                        reference = UUID(status.get("biz_opaque_callback_data", ""))
                    except (ValueError, TypeError, AttributeError):
                        reference = None
                    activity = await self.repository.lock_external(message_id, reference)
                    if activity is None or ranks[event] <= ranks.get(activity.event, -1):
                        continue
                    previous = activity.event
                    activity.external_message_id = message_id
                    activity.event = event
                    await self.repository.audit_change(activity.actor_id, "communication_activities", activity.id,
                        "UPDATE", {"event": previous}, {"event": event, "provider": "meta_cloud"})
        await self.repository.commit()

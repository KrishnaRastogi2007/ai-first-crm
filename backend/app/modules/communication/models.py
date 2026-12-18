"""SQLAlchemy mappings for WhatsApp templates and link requests."""
from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Identity, Index, String, Text, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class WhatsAppTemplate(Base):
    __tablename__ = "whatsapp_templates"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(String(1500))
    active: Mapped[bool] = mapped_column(server_default=text("true"))
    version: Mapped[int] = mapped_column(server_default=text("1"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CommunicationActivity(Base):
    __tablename__ = "communication_activities"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    hcp_id: Mapped[int | None] = mapped_column(ForeignKey("hcps.id", ondelete="SET NULL"))
    template_id: Mapped[int | None] = mapped_column(ForeignKey("whatsapp_templates.id"))
    template_version: Mapped[int | None]
    event: Mapped[str] = mapped_column(Text, server_default=text("'click_to_chat_requested'"))
    request_id: Mapped[UUID] = mapped_column(Uuid, unique=True)
    fingerprint: Mapped[str] = mapped_column(Text)
    batch_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    provider_used: Mapped[str] = mapped_column(String(32), server_default=text("'wa_link'"))
    external_message_id: Mapped[str | None] = mapped_column(String(128), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (Index("ix_communication_hcp", hcp_id, id.desc()),)

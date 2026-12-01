"""Persist scoped consent and human-reviewed voice drafts."""

import sqlalchemy as sa
from alembic import op

revision = "f8613eab740a"
down_revision = "b627a481e095"
branch_labels = None
depends_on = None

SUMMARY_QUEUE = """
    CREATE OR REPLACE FUNCTION queue_meeting_summary() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        {voice_guard}
        IF TG_OP = 'UPDATE' AND (OLD.subject, OLD.notes, OLD.interaction_type)
            IS NOT DISTINCT FROM (NEW.subject, NEW.notes, NEW.interaction_type) THEN
            RETURN NEW;
        END IF;
        NEW.meeting_summary := NULL;
        NEW.summary_available_at := CASE WHEN lower(NEW.interaction_type) = 'meeting'
            AND nullif(trim(NEW.notes),'') IS NOT NULL THEN clock_timestamp() END;
        RETURN NEW;
    END; $$
"""


def upgrade():
    op.create_table(
        "voice_drafts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("request_id", sa.Uuid, nullable=False, unique=True),
        sa.Column("owner_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("hcp_id", sa.Integer, sa.ForeignKey("hcps.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target_id", sa.Integer, sa.ForeignKey("interactions.id", ondelete="CASCADE")),
        sa.Column("purpose", sa.String(120), nullable=False),
        sa.Column("consent_scope", sa.String(120), nullable=False),
        sa.Column("consented_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True)),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("attempts", sa.Integer, nullable=False),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column("recording_hash", sa.String(64)),
        sa.Column("transcript", sa.Text),
        sa.Column("proposal", sa.JSON),
        sa.Column("baseline", sa.JSON),
        sa.Column("review", sa.JSON),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("approved_by", sa.Integer),
        sa.Column("result", sa.JSON),
    )
    for column in ("owner_id", "hcp_id", "target_id", "expires_at"):
        op.create_index(f"ix_voice_drafts_{column}", "voice_drafts", [column])
    op.execute("ALTER TABLE voice_drafts ENABLE ROW LEVEL SECURITY")
    op.execute(SUMMARY_QUEUE.format(voice_guard="""
        IF current_setting('crm.source', true) = 'voice_review' THEN
            NEW.summary_available_at := NULL;
            RETURN NEW;
        END IF;
    """))


def downgrade():
    op.execute(SUMMARY_QUEUE.format(voice_guard=""))
    op.drop_table("voice_drafts")

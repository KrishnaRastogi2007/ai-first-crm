"""Index monthly analytics and historical follow-up completions."""

from alembic import op
import sqlalchemy as sa

revision = "9a4f213bc861"
down_revision = "8c41a75e92bd"


def upgrade():
    op.create_index("ix_interactions_interaction_date", "interactions", ["interaction_date"])
    op.create_index(
        "ix_audit_followup_completions", "audit_events", ["created_at", "actor_id", "record_id"],
        postgresql_where=sa.text("resource='followups' AND action IN ('INSERT','UPDATE') "
                                "AND changes->'status'->>'new'='completed'"),
    )


def downgrade():
    op.drop_index("ix_audit_followup_completions", table_name="audit_events")
    op.drop_index("ix_interactions_interaction_date", table_name="interactions")

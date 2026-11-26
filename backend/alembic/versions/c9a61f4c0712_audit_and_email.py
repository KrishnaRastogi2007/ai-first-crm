"""Case-insensitive account identities and transactional CRM audit events."""

import sqlalchemy as sa
from alembic import op

revision = "c9a61f4c0712"
down_revision = "36d0b9415f8e"
branch_labels = None
depends_on = None


def upgrade():
    # Pre-family rotations cannot be reliably attributed to a device.
    op.execute("UPDATE user_sessions SET revoked_at=now() WHERE revoked_at IS NULL")
    op.create_table("interaction_audio",
        sa.Column("interaction_id", sa.Integer, sa.ForeignKey("interactions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("content", sa.LargeBinary, nullable=False),
        sa.Column("mime_type", sa.String(40), nullable=False))
    op.create_table("password_resets",
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("digest", sa.String(64), nullable=False, unique=True),
        sa.Column("token_version", sa.Integer, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False))
    op.add_column("followups", sa.Column("reminder_sent_at", sa.DateTime(timezone=True)))
    op.add_column("followups", sa.Column("reminder_retry_at", sa.DateTime(timezone=True)))
    op.execute("""
        CREATE FUNCTION reset_followup_reminder() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          NEW.reminder_sent_at = NULL;
          NEW.reminder_retry_at = NULL;
          RETURN NEW;
        END; $$
    """)
    op.execute("""CREATE TRIGGER reschedule_reminder BEFORE UPDATE OF due_date, assigned_to, status
        ON followups FOR EACH ROW WHEN (OLD.due_date IS DISTINCT FROM NEW.due_date OR
        OLD.assigned_to IS DISTINCT FROM NEW.assigned_to OR OLD.status IS DISTINCT FROM NEW.status)
        EXECUTE FUNCTION reset_followup_reminder()""")
    op.create_table("chat_turns",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("conversation_id", sa.String(36), nullable=False),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("reply", sa.Text, nullable=False))
    op.create_index("ix_chat_turn_history", "chat_turns", ["user_id", "conversation_id", "id"])
    op.add_column("interactions", sa.Column("request_key", sa.String(64)))
    op.add_column("interactions", sa.Column("request_hash", sa.String(64)))
    op.create_unique_constraint("uq_interactions_request_key", "interactions", ["request_key"])
    op.create_table("request_limits",
        sa.Column("bucket", sa.String(100), primary_key=True),
        sa.Column("window_id", sa.BigInteger, nullable=False),
        sa.Column("attempts", sa.Integer, nullable=False))
    op.create_index("uq_users_email_lower", "users", [sa.text("lower(email)")], unique=True)
    op.create_table(
        "audit_events",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("actor_id", sa.Integer),
        sa.Column("resource", sa.String(32), nullable=False),
        sa.Column("record_id", sa.Integer, nullable=False),
        sa.Column("action", sa.String(12), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.execute("""
        CREATE FUNCTION record_crm_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          INSERT INTO audit_events(actor_id, resource, record_id, action)
          VALUES (NULLIF(current_setting('crm.actor_id', true), '')::integer,
                  TG_TABLE_NAME, COALESCE(NEW.id, OLD.id), TG_OP);
          RETURN NULL;
        END; $$
    """)
    for table in ("hcps", "interactions", "followups"):
        op.execute(f"CREATE TRIGGER audit_change AFTER INSERT OR UPDATE OR DELETE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION record_crm_change()")
    op.execute("CREATE TRIGGER audit_change AFTER UPDATE OF role, is_active ON users "
               "FOR EACH ROW EXECUTE FUNCTION record_crm_change()")


def downgrade():
    op.execute("DROP TRIGGER reschedule_reminder ON followups")
    op.execute("DROP FUNCTION reset_followup_reminder()")
    op.drop_column("followups", "reminder_retry_at")
    op.drop_table("interaction_audio")
    op.drop_column("followups", "reminder_sent_at")
    op.drop_table("password_resets")
    op.drop_table("chat_turns")
    op.drop_constraint("uq_interactions_request_key", "interactions", type_="unique")
    op.drop_column("interactions", "request_hash")
    op.drop_column("interactions", "request_key")
    op.drop_table("request_limits")
    for table in ("hcps", "interactions", "followups", "users"):
        op.execute(f"DROP TRIGGER audit_change ON {table}")
    op.execute("DROP FUNCTION record_crm_change()")
    op.drop_table("audit_events")
    op.drop_index("uq_users_email_lower", table_name="users")

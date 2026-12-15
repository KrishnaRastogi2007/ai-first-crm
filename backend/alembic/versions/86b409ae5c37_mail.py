"""Persist retry state, Brevo receipts and mail worker heartbeat."""
from alembic import op

revision = "86b409ae5c37"
down_revision = "51f3573d489b"


def reminder_trigger(extra):
    op.execute(f"""
        CREATE OR REPLACE FUNCTION reset_followup_reminder() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          NEW.reminder_sent_at = NULL;
          NEW.reminder_retry_at = NULL;
          {extra}
          RETURN NEW;
        END; $$
    """)


def upgrade():
    op.execute("""ALTER TABLE reset_mail_jobs ADD nonce text,
        ADD attempts integer NOT NULL DEFAULT 0, ADD failed_at timestamptz""")
    op.execute("""ALTER TABLE followups ADD reminder_attempts integer NOT NULL DEFAULT 0,
        ADD reminder_failed_at timestamptz""")
    reminder_trigger("NEW.reminder_attempts = 0; NEW.reminder_failed_at = NULL;")
    op.execute("""CREATE TABLE mail_delivery (
        message_id text PRIMARY KEY, kind text, record_id integer,
        status text NOT NULL, updated_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("""CREATE TABLE mail_heartbeat (
        singleton boolean PRIMARY KEY CHECK(singleton), seen_at timestamptz NOT NULL)""")


def downgrade():
    reminder_trigger("")
    op.drop_table("mail_heartbeat")
    op.drop_table("mail_delivery")
    op.execute("ALTER TABLE followups DROP reminder_attempts, DROP reminder_failed_at")
    op.execute("ALTER TABLE reset_mail_jobs DROP nonce, DROP attempts, DROP failed_at")

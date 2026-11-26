"""Capture field changes and support follow-up request deduplication."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "af72ec501f31"
down_revision = "c9a61f4c0712"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("reset_mail_jobs",
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("token_version", sa.Integer, nullable=False),
        sa.Column("available_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))

    op.add_column("audit_events", sa.Column("changes", JSONB))
    op.add_column("audit_events", sa.Column("source", sa.String(12)))
    op.add_column("followups", sa.Column("request_key", sa.String(64), unique=True))
    op.add_column("followups", sa.Column("request_hash", sa.String(64)))
    op.execute("""
        CREATE OR REPLACE FUNCTION record_crm_change() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
          previous jsonb := to_jsonb(OLD);
          current_data jsonb := to_jsonb(NEW);
          fields text[];
          delta jsonb;
        BEGIN
          fields := CASE TG_TABLE_NAME
            WHEN 'hcps' THEN ARRAY['name','specialty','organization','email','phone','assigned_to']
            WHEN 'interactions' THEN ARRAY['hcp_id','user_id','interaction_type','subject','notes','interaction_date']
            WHEN 'followups' THEN ARRAY['interaction_id','assigned_to','notes','status','due_date']
            WHEN 'users' THEN ARRAY['role','is_active']
          END;
          SELECT jsonb_object_agg(field, CASE WHEN field = 'notes'
            THEN jsonb_build_object('changed',true)
            ELSE jsonb_build_object('old',previous->field,'new',current_data->field) END)
          INTO delta FROM unnest(fields) AS field
          WHERE coalesce(previous->field, 'null'::jsonb)
              IS DISTINCT FROM coalesce(current_data->field, 'null'::jsonb);
          IF delta IS NOT NULL THEN
            INSERT INTO audit_events(actor_id, resource, record_id, action, changes, source)
            VALUES(NULLIF(current_setting('crm.actor_id', true), '')::integer,
                   TG_TABLE_NAME, COALESCE(NEW.id,OLD.id), TG_OP, delta,
                   COALESCE(NULLIF(current_setting('crm.source',true),''),'system'));
          END IF;
          RETURN NULL;
        END; $$
    """)


def downgrade():
    op.drop_table("reset_mail_jobs")
    op.execute("""
        CREATE OR REPLACE FUNCTION record_crm_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          INSERT INTO audit_events(actor_id, resource, record_id, action)
          VALUES(NULLIF(current_setting('crm.actor_id', true), '')::integer,
                 TG_TABLE_NAME, COALESCE(NEW.id,OLD.id), TG_OP);
          RETURN NULL;
        END; $$
    """)
    op.drop_column("audit_events", "source")
    op.drop_column("audit_events", "changes")
    op.drop_column("followups", "request_key")
    op.drop_column("followups", "request_hash")

"""Guard product edits and compliance reviews against stale writes."""
from alembic import op
import sqlalchemy as sa

revision = "81f4c3d2a960"
down_revision = "3017dd7d106e"
branch_labels = None
depends_on = None


def configure_audit(include_products):
    # Keep existing audit fields and note redaction on upgrade and downgrade.
    extra = ", 'discussed_products'" if include_products else ""
    op.execute(f"""
        CREATE OR REPLACE FUNCTION record_crm_change() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
          previous jsonb := to_jsonb(OLD);
          current_data jsonb := to_jsonb(NEW);
          fields text[];
          delta jsonb;
        BEGIN
          fields := CASE TG_TABLE_NAME
            WHEN 'hcps' THEN ARRAY['name','specialty','organization','email','phone','assigned_to']
            WHEN 'interactions' THEN ARRAY['hcp_id','user_id','interaction_type','subject','notes','interaction_date'{extra}]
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


def upgrade():
    configure_audit(True)
    op.add_column("products", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.create_index("ix_products_status_id", "products", ["status", "id"])


def downgrade():
    configure_audit(False)
    op.drop_index("ix_products_status_id", table_name="products")
    op.drop_column("products", "version")

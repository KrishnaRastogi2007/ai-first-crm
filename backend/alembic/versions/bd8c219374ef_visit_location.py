"""Optional GPS check-ins and presence-only metadata on interaction inserts."""

import sqlalchemy as sa

from alembic import op

revision = "bd8c219374ef"
down_revision = "9a4f213bc861"
branch_labels = None
depends_on = None


def configure_audit(include_gps):
    # Preserve the existing field allowlist and note redaction.
    gps = """
          IF TG_TABLE_NAME = 'interactions' AND TG_OP = 'INSERT' THEN
            delta := delta || jsonb_build_object('gps_verified',
              current_data->>'visit_latitude' IS NOT NULL AND
              current_data->>'visit_longitude' IS NOT NULL);
          END IF;
    """ if include_gps else ""
    op.execute(f"""
        CREATE OR REPLACE FUNCTION record_crm_change() RETURNS trigger
        LANGUAGE plpgsql AS $$
        DECLARE
          previous jsonb := to_jsonb(OLD);
          current_data jsonb := to_jsonb(NEW);
          fields text[];
          delta jsonb;
        BEGIN
          fields := CASE TG_TABLE_NAME
            WHEN 'hcps' THEN ARRAY[
              'name','specialty','organization','email','phone','assigned_to']
            WHEN 'interactions' THEN ARRAY[
              'hcp_id','user_id','interaction_type','subject','notes',
              'interaction_date', 'discussed_products']
            WHEN 'followups' THEN ARRAY[
              'interaction_id','assigned_to','notes','status','due_date']
            WHEN 'users' THEN ARRAY['role','is_active']
          END;
          SELECT jsonb_object_agg(field, CASE WHEN field = 'notes'
            THEN jsonb_build_object('changed',true)
            ELSE jsonb_build_object(
              'old',previous->field,'new',current_data->field) END)
          INTO delta FROM unnest(fields) AS field
          WHERE coalesce(previous->field, 'null'::jsonb)
              IS DISTINCT FROM coalesce(current_data->field, 'null'::jsonb);
          {gps}
          IF delta IS NOT NULL THEN
            INSERT INTO audit_events(
              actor_id, resource, record_id, action, changes, source)
            VALUES(NULLIF(current_setting('crm.actor_id', true), '')::integer,
                   TG_TABLE_NAME, COALESCE(NEW.id,OLD.id), TG_OP, delta,
                   COALESCE(NULLIF(current_setting('crm.source',true),''),'system'));
          END IF;
          RETURN NULL;
        END; $$
    """)


def upgrade():
    for name in ("visit_latitude", "visit_longitude", "visit_location_accuracy_m"):
        op.add_column("interactions", sa.Column(name, sa.Float(), nullable=True))
    op.add_column(
        "interactions",
        sa.Column("location_captured_at", sa.DateTime(timezone=True), nullable=True),
    )
    configure_audit(True)


def downgrade():
    configure_audit(False)
    op.drop_column("interactions", "location_captured_at")
    for name in ("visit_latitude", "visit_longitude", "visit_location_accuracy_m"):
        op.drop_column("interactions", name)

"""Queue summaries for new meetings and invalidate them when the source changes."""
from alembic import op
import sqlalchemy as sa

revision = "f4c429e3aa70"
down_revision = "af72ec501f31"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("interactions", sa.Column("meeting_summary", sa.Text()))
    op.add_column("interactions", sa.Column("summary_available_at", sa.DateTime(timezone=True)))
    op.execute("""CREATE INDEX ix_interactions_pending_summary ON interactions(summary_available_at)
                  WHERE summary_available_at IS NOT NULL""")
    op.execute("""
        CREATE FUNCTION queue_meeting_summary() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE' AND (OLD.subject, OLD.notes, OLD.interaction_type)
                IS NOT DISTINCT FROM (NEW.subject, NEW.notes, NEW.interaction_type) THEN
                RETURN NEW;
            END IF;
            NEW.meeting_summary := NULL;
            NEW.summary_available_at := CASE WHEN lower(NEW.interaction_type) = 'meeting'
                AND nullif(trim(NEW.notes),'') IS NOT NULL THEN clock_timestamp() END;
            RETURN NEW;
        END; $$""")
    op.execute("""CREATE TRIGGER queue_summary BEFORE INSERT OR UPDATE OF subject, notes, interaction_type
                  ON interactions FOR EACH ROW EXECUTE FUNCTION queue_meeting_summary()""")


def downgrade():
    op.execute("DROP TRIGGER queue_summary ON interactions")
    op.execute("DROP FUNCTION queue_meeting_summary()")
    op.drop_index("ix_interactions_pending_summary", table_name="interactions")
    op.drop_column("interactions", "summary_available_at")
    op.drop_column("interactions", "meeting_summary")

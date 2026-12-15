"""Invalidate summaries when structured interaction facts change."""
from alembic import op

revision = "93ac2847be10"
down_revision = "81f4c3d2a960"


def upgrade():
    # Keep automatic processing limited to meetings with notes, as before.
    op.execute("""
        CREATE FUNCTION invalidate_structured_summary() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF current_setting('crm.source', true) = 'voice_review' THEN
                RETURN NEW;
            END IF;
            NEW.meeting_summary := NULL;
            NEW.summary_available_at := CASE WHEN lower(NEW.interaction_type) = 'meeting'
                AND nullif(trim(NEW.notes), '') IS NOT NULL THEN clock_timestamp() END;
            RETURN NEW;
        END; $$
    """)
    op.execute("""
        CREATE TRIGGER invalidate_structured_summary
        BEFORE UPDATE OF details, discussed_products, interaction_date ON interactions
        FOR EACH ROW WHEN (
            OLD.details::jsonb IS DISTINCT FROM NEW.details::jsonb OR
            OLD.discussed_products::jsonb IS DISTINCT FROM NEW.discussed_products::jsonb OR
            OLD.interaction_date IS DISTINCT FROM NEW.interaction_date
        ) EXECUTE FUNCTION invalidate_structured_summary()
    """)


def downgrade():
    op.execute("DROP TRIGGER invalidate_structured_summary ON interactions")
    op.execute("DROP FUNCTION invalidate_structured_summary()")

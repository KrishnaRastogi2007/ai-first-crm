"""Allow WhatsApp activities without a saved template."""
from alembic import op

revision = "7efa216bd803"
down_revision = "b7ae392c5101"


def upgrade():
    op.alter_column("communication_activities", "template_version", nullable=True)


def downgrade():
    # Preserve AI activity history when returning to the original schema.
    op.execute("UPDATE communication_activities SET template_version = 0 WHERE template_version IS NULL")
    op.alter_column("communication_activities", "template_version", nullable=False)

"""Allow removing templates while keeping communication activity history."""
from alembic import op
import sqlalchemy as sa

revision = "94bf2c971a06"
down_revision = "7efa216bd803"


def upgrade():
    op.add_column("whatsapp_templates", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("whatsapp_templates", "deleted_at")

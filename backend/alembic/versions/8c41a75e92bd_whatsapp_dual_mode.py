"""Add WhatsApp provider and bulk activity tracking."""
from alembic import op
import sqlalchemy as sa

revision = "8c41a75e92bd"
down_revision = "2cb62f91a7d4"


def upgrade():
    op.add_column("communication_activities", sa.Column("batch_id", sa.Uuid(), nullable=True))
    op.add_column("communication_activities", sa.Column("provider_used", sa.String(32), server_default="wa_link", nullable=False))
    op.add_column("communication_activities", sa.Column("external_message_id", sa.String(128), nullable=True))
    op.create_index("ix_communication_activities_batch_id", "communication_activities", ["batch_id"])
    op.create_index("ix_communication_activities_external_message_id", "communication_activities", ["external_message_id"], unique=True)


def downgrade():
    op.drop_index("ix_communication_activities_external_message_id", table_name="communication_activities")
    op.drop_index("ix_communication_activities_batch_id", table_name="communication_activities")
    op.drop_column("communication_activities", "external_message_id")
    op.drop_column("communication_activities", "provider_used")
    op.drop_column("communication_activities", "batch_id")

"""Store product name and ID snapshots on CRM interactions."""
from alembic import op
import sqlalchemy as sa

revision = "3017dd7d106e"
down_revision = "7d622c2d07d9"


def upgrade():
    op.add_column("interactions", sa.Column("discussed_products", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("interactions", "discussed_products")

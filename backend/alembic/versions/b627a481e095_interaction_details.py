"""Store structured field visit details alongside the existing notes."""
import sqlalchemy as sa
from alembic import op

revision = "b627a481e095"
down_revision = "f4c429e3aa70"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("interactions", sa.Column("details", sa.JSON()))


def downgrade():
    op.drop_column("interactions", "details")

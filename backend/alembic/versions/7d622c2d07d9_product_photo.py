"""Store a normalized photo per catalog product."""
from alembic import op

revision = "7d622c2d07d9"
down_revision = "1ee85f60a412"


def upgrade():
    op.execute("ALTER TABLE products ADD COLUMN photo bytea")


def downgrade():
    op.execute("ALTER TABLE products DROP COLUMN photo")

"""Track send, error and complaint timestamps on mail receipts."""

from alembic import op

revision = "42ac930d16ef"
down_revision = "86b409ae5c37"


def upgrade():
    op.execute("""
        ALTER TABLE mail_delivery
            ADD COLUMN sent_at timestamptz,
            ADD COLUMN error_at timestamptz,
            ADD COLUMN complaint_at timestamptz
    """)


def downgrade():
    op.execute("ALTER TABLE mail_delivery DROP sent_at, DROP error_at, DROP complaint_at")

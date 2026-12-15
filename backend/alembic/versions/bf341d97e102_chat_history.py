"""Timestamp new assistant exchanges without assigning fake dates to old chats."""
from alembic import op

revision = "bf341d97e102"
down_revision = "42ac930d16ef"


def upgrade():
    op.execute("ALTER TABLE chat_turns ADD COLUMN created_at timestamptz")
    op.execute("ALTER TABLE chat_turns ALTER COLUMN created_at SET DEFAULT now()")
    op.create_index("ix_chat_user_history", "chat_turns", ["user_id", "id"])
    op.create_index("ix_chat_expiry", "chat_turns", ["created_at"])


def downgrade():
    op.drop_index("ix_chat_user_history", table_name="chat_turns")
    op.drop_column("chat_turns", "created_at")

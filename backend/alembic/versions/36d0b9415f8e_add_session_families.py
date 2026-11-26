"""Link rotated tokens to a device session.

Revision ID: 36d0b9415f8e
Revises: 9395c3a13965
"""

import sqlalchemy as sa
from alembic import op

revision = "36d0b9415f8e"
down_revision = "9395c3a13965"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("user_sessions", sa.Column("session_family_id", sa.String(36)))
    sessions = sa.table(
        "user_sessions", sa.column("session_family_id"), sa.column("refresh_token_jti")
    )
    # Existing rows have no recorded rotation lineage.
    op.execute(sessions.update().values(session_family_id=sessions.c.refresh_token_jti))
    op.alter_column("user_sessions", "session_family_id", nullable=False)
    op.create_index(
        "uq_user_sessions_active_family",
        "user_sessions",
        ["session_family_id"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_user_sessions_active_family", table_name="user_sessions")
    op.drop_column("user_sessions", "session_family_id")

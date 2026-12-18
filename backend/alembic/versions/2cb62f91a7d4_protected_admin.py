"""Protect the configured bootstrap administrator."""
from alembic import op
import sqlalchemy as sa

from app.core.config import settings

revision = "2cb62f91a7d4"
down_revision = "94bf2c971a06"


def upgrade():
    op.add_column("users", sa.Column("is_protected_admin", sa.Boolean(), server_default=sa.false(), nullable=False))
    db = op.get_bind()
    email = settings.INITIAL_ADMIN_EMAIL.strip().lower()
    account = db.execute(
        sa.text("SELECT id, role, is_active FROM users WHERE lower(email) = :email"),
        {"email": email},
    ).mappings().one_or_none() if email else None
    if account is not None:
        if account["role"] != "admin" or not account["is_active"]:
            raise RuntimeError("The configured initial admin must be an active administrator.")
        db.execute(sa.text("UPDATE users SET is_protected_admin = true WHERE id = :id"), {"id": account["id"]})
    elif db.scalar(sa.text("SELECT EXISTS(SELECT 1 FROM users WHERE role = 'admin')")):
        raise RuntimeError("Set INITIAL_ADMIN_EMAIL to the existing bootstrap administrator before upgrading.")

    op.create_check_constraint("ck_users_protected_admin_active", "users",
                               "NOT is_protected_admin OR (role = 'admin' AND is_active)")
    op.create_index("uq_users_protected_admin", "users", ["is_protected_admin"], unique=True,
                    postgresql_where=sa.text("is_protected_admin"))
    op.execute("""
        CREATE FUNCTION protect_initial_admin() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.is_protected_admin THEN
                IF TG_OP = 'DELETE' THEN
                    RAISE EXCEPTION 'Protected initial administrator cannot be deleted' USING ERRCODE = 'check_violation';
                END IF;
                IF NOT NEW.is_protected_admin OR NEW.role <> 'admin' OR NOT NEW.is_active THEN
                    RAISE EXCEPTION 'Protected initial administrator cannot be modified' USING ERRCODE = 'check_violation';
                END IF;
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $$;
    """)
    op.execute("""
        CREATE TRIGGER users_protect_initial_admin
        BEFORE UPDATE OR DELETE ON users FOR EACH ROW EXECUTE FUNCTION protect_initial_admin();
    """)


def downgrade():
    op.execute("DROP TRIGGER users_protect_initial_admin ON users")
    op.execute("DROP FUNCTION protect_initial_admin()")
    op.drop_index("uq_users_protected_admin", table_name="users")
    op.drop_constraint("ck_users_protected_admin_active", "users", type_="check")
    op.drop_column("users", "is_protected_admin")

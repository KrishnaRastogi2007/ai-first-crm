import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

import asyncio
from logging.config import fileConfig
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config
from alembic import context
from app.core.config import settings
from app.db.base import Base
from app.modules.auth.models import Users,UserSession
from app.modules.interaction.models import Interaction, VoiceDraft
from app.modules.followup.models import FollowUp
from app.modules.hcp.models import HCP
from app.modules.communication import models as communication_models

config = context.config


if config.config_file_name is not None:
    fileConfig(config.config_file_name)


# Database URL .env -> config.py -> settings se aa raha hai
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL.replace("%", "%%"))


# Alembic ko saare SQLAlchemy models ki metadata do
target_metadata = Base.metadata


# Explicit SQL migrations own these objects used by raw SQL repositories.
def include_object(obj, name, type_, reflected, compare_to):
    if reflected and compare_to is None:
        if type_ == "table" and name in {
            "reset_mail_jobs", "interaction_audio", "password_resets", "chat_turns",
            "request_limits", "audit_events", "mail_delivery", "mail_heartbeat", "products", "interaction_reviews",
        }:
            return False
        if type_ == "column" and (obj.table.name, name) in {
            ("followups", "reminder_attempts"), ("followups", "reminder_failed_at"),
            ("followups", "reminder_retry_at"), ("followups", "reminder_sent_at"),
            ("interactions", "summary_available_at"),
        }:
            return False
        if type_ == "index" and name in {"uq_users_email_lower", "ix_interactions_pending_summary"}:
            return False
    return True


def run_migrations_offline() -> None:

    url = config.get_main_option("sqlalchemy.url")

    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:

    context.configure(
        connection=connection, target_metadata=target_metadata, compare_type=True, include_object=include_object
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:

    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:

    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

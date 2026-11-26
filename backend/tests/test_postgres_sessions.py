"""Set CRM_TEST_DATABASE_URL to an isolated, migrated PostgreSQL test database."""

import asyncio
import os
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.security import hash_password
from app.modules.auth.models import Users
from app.modules.auth.repository import UserRepository
from app.modules.auth.service import UserService


@pytest.mark.asyncio
@pytest.mark.skipif(not os.getenv("CRM_TEST_DATABASE_URL"), reason="requires isolated PostgreSQL")
async def test_concurrent_session_changes():
    engine = create_async_engine(os.environ["CRM_TEST_DATABASE_URL"])
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    email = f"{uuid4()}@example.com"
    password = "Original-test-password8"

    async def call(method, *args):
        async with sessions() as db:
            service = UserService(UserRepository(db))
            return await getattr(service, method)(*args)

    try:
        async with sessions() as db:
            user = Users(name="Concurrency test", email=email, password_hash=await hash_password(password))
            db.add(user)
            await db.commit()
            uid = user.id
        login = await call("login_user", email, password)
        refresh = login["refresh_token"]
        rotations = await asyncio.gather(*(call("refresh_user_session", refresh) for _ in range(2)))
        assert sum(bool(result) for result in rotations) == 1
        current = next(result for result in rotations if result)
        assert await call("refresh_user_session", current["refresh_token"]) is None
        current = await call("login_user", email, password)
        rotated, logged_out = await asyncio.gather(
            call("refresh_user_session", current["refresh_token"]),
            call("logout_user_session", current["refresh_token"]),
        )
        assert logged_out
        assert await call("refresh_user_session", (rotated or current)["refresh_token"]) is None

        async with sessions() as db:
            repository = UserRepository(db)
            user = await repository.get_by_id(uid)
            changed, concurrent_login = await asyncio.gather(
                UserService(repository).change_password(user, password, "Replacement-test-password9"),
                call("login_user", email, password),
            )
            assert changed
            if concurrent_login:
                assert await call("refresh_user_session", concurrent_login["refresh_token"]) is None
            assert await call("login_user", email, password) is None
            assert await call("login_user", email, "Replacement-test-password9")
    finally:
        await engine.dispose()

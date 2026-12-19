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


@pytest.mark.asyncio
@pytest.mark.skipif(not os.getenv("CRM_TEST_DATABASE_URL"), reason="requires isolated PostgreSQL")
async def test_browser_cookie_session(monkeypatch):
    from types import SimpleNamespace
    from httpx import ASGITransport, AsyncClient
    from app.api.v1 import browser_session
    from app.core.config import settings
    from app.db.database import get_db
    from app.main import app

    engine = create_async_engine(os.environ["CRM_TEST_DATABASE_URL"])
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    email = f"{uuid4()}@example.com"
    password = "Browser-test-password8"
    other_email = f"{uuid4()}@example.com"
    origin = "https://crm.example.test"
    monkeypatch.setattr(browser_session, "settings", SimpleNamespace(
        APP_ENV="production", CORS_ALLOWED_ORIGINS=[origin], API_BASE_URL="https://api.example.test",
        JWT_REFRESH_TOKEN_EXPIRE_DAYS=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS,
    ))

    async def test_db():
        async with sessions() as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, test_db)
    try:
        async with sessions.begin() as db:
            encoded = await hash_password(password)
            user = Users(name="Browser session test", email=email, password_hash=encoded, role="sales_manager")
            other = Users(name="Other browser session", email=other_email, password_hash=encoded, role="field_representative")
            db.add_all([user, other])
        path = "/api/v1/auth/browser"
        headers = {"Origin": origin, "X-CRM-Session": "1"}
        async with AsyncClient(transport=ASGITransport(app=app, client=("192.0.2.84", 12345)),
                               base_url=origin) as client:
            credentials = {"username": email, "password": password}
            assert (await client.post(path + "/login", data=credentials)).status_code == 403
            assert (await client.post(path + "/login", data=credentials, headers={**headers, "Origin": "https://wrong.example.test"})).status_code == 403
            login = await client.post(path + "/login", data=credentials, headers=headers)
            assert login.status_code == 200, login.text
            assert "refresh_token" not in login.json()
            cookie = login.headers["set-cookie"].lower()
            assert all(flag in cookie for flag in ("httponly", "secure", "samesite=strict", "path=/api/v1/auth/browser", "max-age="))
            old_cookie = client.cookies.get(browser_session.COOKIE_NAME)
            access = login.json()["access_token"]
            assert (await client.get("/api/v1/users/me", headers={"Authorization": "Bearer " + access})).status_code == 200
            refreshed = await client.post(path + "/refresh", headers=headers)
            assert refreshed.status_code == 200, refreshed.text
            assert refreshed.json()["access_token"] != access
            assert "refresh_token" not in refreshed.json()
            assert client.cookies.get(browser_session.COOKIE_NAME) != old_cookie
            assert (await client.get("/api/v1/users/me")).status_code == 401
            signed_in_again = await client.post(path + "/login", data=credentials, headers=headers)
            assert signed_in_again.status_code == 200
            assert (await client.get("/api/v1/users/me", headers={"Authorization": "Bearer " + refreshed.json()["access_token"]})).status_code == 401
            logout = await client.post(path + "/logout", headers=headers)
            assert logout.status_code == 204 and "max-age=0" in logout.headers["set-cookie"].lower()
            assert (await client.get("/api/v1/users/me", headers={"Authorization": "Bearer " + signed_in_again.json()["access_token"]})).status_code == 401
            assert (await client.post(path + "/refresh", headers=headers)).status_code == 401
            # Multiple accounts in different tabs share one browser cookie jar.
            first_path = f"{path}/{uuid4()}"
            second_path = f"{path}/{uuid4()}"
            for tab_path, identity in ((first_path, email), (second_path, other_email)):
                signed_in = await client.post(tab_path + "/login", data={"username": identity, "password": password}, headers=headers)
                assert signed_in.status_code == 200, signed_in.text
                assert f"Path={tab_path}/" in signed_in.headers["set-cookie"]
            for tab_path, role in ((first_path, "sales_manager"), (second_path, "field_representative")):
                restored = await client.post(tab_path + "/refresh", headers=headers)
                assert restored.status_code == 200, restored.text
                profile = await client.get("/api/v1/users/me", headers={"Authorization": "Bearer " + restored.json()["access_token"]})
                assert profile.json()["role"] == role
            assert (await client.post(first_path + "/logout", headers=headers)).status_code == 204
            assert (await client.post(first_path + "/refresh", headers=headers)).status_code == 401
            assert (await client.post(second_path + "/refresh", headers=headers)).status_code == 200
    finally:
        await engine.dispose()

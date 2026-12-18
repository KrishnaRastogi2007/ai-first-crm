from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.middleware import rate_limit
from app.api.v1.auth import router as auth_router
from app.core.dependencies import get_current_user, get_user_service
from app.core.exceptions import register_exception_handlers
from app.core.security import create_access_token
from app.db.base import Base
from app.modules.auth.models import Users, UserSession
from app.modules.auth.repository import UserRepository
from app.modules.auth.schemas import UserCreate, UserRole
from app.modules.auth.service import DUMMY_PASSWORD_HASH, UserService, get_device_name


# ----------------------------------------
# Device detection tests
# ----------------------------------------

def test_get_device_name_with_unknown_user_agent():
    result = get_device_name("CustomUnknownAgent/1.0")

    assert result == "Unknown Browser on Unknown OS"


def test_get_device_name_without_user_agent():
    result = get_device_name(None)

    assert result is None


def test_get_device_name_with_brave_client_hint():
    user_agent = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/155.0.0.0 Safari/537.36"
    )
    client_hint = (
        '"Brave";v="155", "Chromium";v="155", '
        '"Not(A:Brand";v="24"'
    )

    result = get_device_name(user_agent, client_hint)

    assert result == "Brave on Windows"


# ----------------------------------------
# Login unit tests
# ----------------------------------------

@pytest.mark.asyncio
async def test_login_user_success(monkeypatch):
    user = SimpleNamespace(
        id=1,
        email="test@example.com",
        password_hash="hashed-password",
        is_active=True,
        token_version=0,
    )

    repository = SimpleNamespace(
        get_by_email=AsyncMock(return_value=user),
        create_session=AsyncMock(return_value=True),
    )

    service = UserService(repository)

    monkeypatch.setattr(
        "app.modules.auth.service.verify_password",
        AsyncMock(return_value=True),
    )
    monkeypatch.setattr(
        "app.modules.auth.service.create_access_token",
        lambda *args, **kwargs: "test-access-token",
    )
    monkeypatch.setattr(
        "app.modules.auth.service.create_refresh_token",
        lambda user_id: "test-refresh-token",
    )
    monkeypatch.setattr(
        "app.modules.auth.service.decode_refresh_token",
        lambda token: {
            "exp": int(datetime.now(timezone.utc).timestamp()) + 3600,
            "jti": "test-session-jti",
        },
    )

    result = await service.login_user(
        email="test@example.com",
        password="correct-password",
        ip_address="127.0.0.1",
        user_agent="CustomUnknownAgent/1.0",
    )

    assert result == {
        "access_token": "test-access-token",
        "refresh_token": "test-refresh-token",
        "token_type": "bearer",
    }

    repository.get_by_email.assert_awaited_once_with(
        "test@example.com"
    )
    repository.create_session.assert_awaited_once()

    created_session = repository.create_session.await_args.args[0]

    assert repository.create_session.await_args.kwargs["expected_token_version"] == 0
    assert created_session.user_id == 1
    assert created_session.refresh_token_jti == "test-session-jti"
    assert created_session.session_family_id == "test-session-jti"
    assert created_session.ip_address == "127.0.0.1"
    assert created_session.device_name == (
        "Unknown Browser on Unknown OS"
    )


@pytest.mark.asyncio
async def test_login_user_wrong_password(monkeypatch):
    user = SimpleNamespace(
        id=1,
        email="test@example.com",
        password_hash="hashed-password",
        is_active=True,
        token_version=0,
    )

    repository = SimpleNamespace(
        get_by_email=AsyncMock(return_value=user),
        create_session=AsyncMock(),
    )

    service = UserService(repository)

    verify_password_mock = AsyncMock(return_value=False)

    monkeypatch.setattr(
        "app.modules.auth.service.verify_password",
        verify_password_mock,
    )

    result = await service.login_user(
        email="test@example.com",
        password="wrong-password",
    )

    assert result is None

    verify_password_mock.assert_awaited_once_with(
        "wrong-password",
        "hashed-password",
    )
    repository.create_session.assert_not_awaited()


@pytest.mark.asyncio
async def test_login_user_when_user_does_not_exist(monkeypatch):
    repository = SimpleNamespace(
        get_by_email=AsyncMock(return_value=None),
        create_session=AsyncMock(),
    )

    service = UserService(repository)

    verify_mock = AsyncMock(return_value=True)
    monkeypatch.setattr("app.modules.auth.service.verify_password", verify_mock)
    result = await service.login_user(
        email="missing@example.com",
        password="any-password",
    )

    assert result is None

    repository.get_by_email.assert_awaited_once_with(
        "missing@example.com"
    )
    verify_mock.assert_awaited_once_with("any-password", DUMMY_PASSWORD_HASH)
    repository.create_session.assert_not_awaited()


@pytest.mark.asyncio
async def test_login_endpoint_rate_limit_expires(monkeypatch):
    now = 100.0
    monkeypatch.setattr(rate_limit, "monotonic", lambda: now)
    monkeypatch.setattr(rate_limit, "_login_windows", OrderedDict())
    monkeypatch.setattr(rate_limit, "LOGIN_ATTEMPTS", 2)
    login_user = AsyncMock(return_value=None)
    app = FastAPI()
    app.include_router(auth_router)
    register_exception_handlers(app)
    app.dependency_overrides[get_user_service] = lambda: SimpleNamespace(
        login_user=login_user,
    )
    data = {"username": "test@example.com", "password": "wrong-password"}

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        for _ in range(2):
            response = await client.post("/auth/login", data=data)
            assert response.status_code == 401
            assert response.headers["WWW-Authenticate"] == "Bearer"

        response = await client.post("/auth/login", data=data)
        assert response.status_code == 429
        assert response.headers["Retry-After"] == str(rate_limit.LOGIN_WINDOW_SECONDS)
        assert login_user.await_count == 2

        now += rate_limit.LOGIN_WINDOW_SECONDS
        response = await client.post("/auth/login", data=data)
        assert response.status_code == 401
        assert login_user.await_count == 3


@pytest.mark.asyncio
async def test_login_user_when_account_is_inactive(monkeypatch):
    user = SimpleNamespace(
        id=1,
        email="inactive@example.com",
        password_hash="hashed-password",
        is_active=False,
        token_version=0,
    )

    repository = SimpleNamespace(
        get_by_email=AsyncMock(return_value=user),
        create_session=AsyncMock(),
    )

    service = UserService(repository)

    verify_password_mock = AsyncMock(return_value=True)

    monkeypatch.setattr(
        "app.modules.auth.service.verify_password",
        verify_password_mock,
    )

    result = await service.login_user(
        email="inactive@example.com",
        password="correct-password",
    )

    assert result is None

    verify_password_mock.assert_awaited_once()
    repository.create_session.assert_not_awaited()


@pytest.mark.asyncio
async def test_refresh_user_session_success(monkeypatch):
    from datetime import timedelta

    now = datetime.now(timezone.utc)

    old_session = SimpleNamespace(
        user_id=1,
        refresh_token_jti="old-jti",
        session_family_id="device-session",
        ip_address="127.0.0.1",
        user_agent="CustomUnknownAgent/1.0",
        device_name="Test Browser on Test OS",
        expires_at=now + timedelta(hours=1),
        revoked_at=None,
    )

    user = SimpleNamespace(
        id=1,
        is_active=True,
        token_version=0,
    )

    repository = SimpleNamespace(
        get_session_by_jti=AsyncMock(return_value=old_session),
        get_by_id=AsyncMock(return_value=user),
        rotate_session=AsyncMock(return_value=True),
    )

    service = UserService(repository)

    def fake_decode_refresh_token(token):
        if token == "old-refresh-token":
            return {
                "jti": "old-jti",
                "sub": "1",
            }

        if token == "new-refresh-token":
            return {
                "jti": "new-jti",
                "exp": int(
                    (datetime.now(timezone.utc) + timedelta(hours=1))
                    .timestamp()
                ),
            }

        return None

    monkeypatch.setattr(
        "app.modules.auth.service.decode_refresh_token",
        fake_decode_refresh_token,
    )
    monkeypatch.setattr(
        "app.modules.auth.service.create_access_token",
        lambda *args, **kwargs: "new-access-token",
    )
    monkeypatch.setattr(
        "app.modules.auth.service.create_refresh_token",
        lambda user_id: "new-refresh-token",
    )

    result = await service.refresh_user_session(
        "old-refresh-token"
    )

    assert result == {
        "access_token": "new-access-token",
        "refresh_token": "new-refresh-token",
        "token_type": "bearer",
    }

    repository.get_session_by_jti.assert_awaited_once_with(
        "old-jti"
    )
    repository.get_by_id.assert_awaited_once_with(1)
    repository.rotate_session.assert_awaited_once()

    rotation_args = repository.rotate_session.await_args.kwargs

    assert rotation_args["old_jti"] == "old-jti"
    assert rotation_args["user_id"] == 1
    assert rotation_args["expected_token_version"] == user.token_version

    new_session = rotation_args["new_session"]

    assert new_session.refresh_token_jti == "new-jti"
    assert new_session.session_family_id == old_session.session_family_id
    assert new_session.user_id == 1
    assert new_session.ip_address == "127.0.0.1"
    assert new_session.user_agent == "CustomUnknownAgent/1.0"
    assert new_session.device_name == "Test Browser on Test OS"


@pytest.mark.asyncio
async def test_refresh_user_session_rejects_expired_session(
    monkeypatch,
):
    from datetime import timedelta

    old_session = SimpleNamespace(
        user_id=1,
        refresh_token_jti="expired-jti",
        ip_address="127.0.0.1",
        user_agent="TestAgent/1.0",
        device_name="Test Browser on Test OS",
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
        revoked_at=None,
    )

    repository = SimpleNamespace(
        get_session_by_jti=AsyncMock(return_value=old_session),
        get_by_id=AsyncMock(),
        rotate_session=AsyncMock(),
    )

    service = UserService(repository)

    monkeypatch.setattr(
        "app.modules.auth.service.decode_refresh_token",
        lambda token: {
            "jti": "expired-jti",
            "sub": "1",
        },
    )

    result = await service.refresh_user_session(
        "expired-refresh-token"
    )

    assert result is None

    repository.get_session_by_jti.assert_awaited_once_with(
        "expired-jti"
    )
    repository.get_by_id.assert_not_awaited()
    repository.rotate_session.assert_not_awaited()

@pytest.mark.asyncio
async def test_refresh_user_session_rejects_revoked_session(
    monkeypatch,
):
    from datetime import timedelta

    old_session = SimpleNamespace(
        user_id=1,
        refresh_token_jti="revoked-jti",
        ip_address="127.0.0.1",
        user_agent="TestAgent/1.0",
        device_name="Test Browser on Test OS",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        revoked_at=datetime.now(timezone.utc),
    )

    repository = SimpleNamespace(
        get_session_by_jti=AsyncMock(return_value=old_session),
        get_by_id=AsyncMock(),
        rotate_session=AsyncMock(),
    )

    service = UserService(repository)

    monkeypatch.setattr(
        "app.modules.auth.service.decode_refresh_token",
        lambda token: {
            "jti": "revoked-jti",
            "sub": "1",
        },
    )

    result = await service.refresh_user_session(
        "revoked-refresh-token"
    )

    assert result is None

    repository.get_session_by_jti.assert_awaited_once_with(
        "revoked-jti"
    )
    repository.get_by_id.assert_not_awaited()
    repository.rotate_session.assert_not_awaited()

@pytest.mark.asyncio
async def test_refresh_user_session_rejects_invalid_token(
    monkeypatch,
):
    repository = SimpleNamespace(
        get_session_by_jti=AsyncMock(),
        get_by_id=AsyncMock(),
        rotate_session=AsyncMock(),
    )

    service = UserService(repository)

    monkeypatch.setattr(
        "app.modules.auth.service.decode_refresh_token",
        lambda token: None,
    )

    result = await service.refresh_user_session(
        "invalid-refresh-token"
    )

    assert result is None

    repository.get_session_by_jti.assert_not_awaited()
    repository.get_by_id.assert_not_awaited()
    repository.rotate_session.assert_not_awaited()

@pytest.mark.asyncio
async def test_refresh_user_session_when_rotation_fails(
    monkeypatch,
):
    from datetime import timedelta

    old_session = SimpleNamespace(
        user_id=1,
        refresh_token_jti="old-jti",
        session_family_id="device-session",
        ip_address="127.0.0.1",
        user_agent="TestAgent/1.0",
        device_name="Test Browser on Test OS",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        revoked_at=None,
    )

    user = SimpleNamespace(
        id=1,
        is_active=True,
        token_version=0,
    )

    repository = SimpleNamespace(
        get_session_by_jti=AsyncMock(return_value=old_session),
        get_by_id=AsyncMock(return_value=user),
        rotate_session=AsyncMock(return_value=False),
    )

    service = UserService(repository)

    def fake_decode_refresh_token(token):
        if token == "old-refresh-token":
            return {"jti": "old-jti", "sub": "1"}

        if token == "new-refresh-token":
            from datetime import timedelta

            return {
                "jti": "new-jti",
                "exp": int(
                    (
                        datetime.now(timezone.utc)
                        + timedelta(hours=1)
                    ).timestamp()
                ),
            }

        return None

    monkeypatch.setattr(
        "app.modules.auth.service.decode_refresh_token",
        fake_decode_refresh_token,
    )
    monkeypatch.setattr(
        "app.modules.auth.service.create_access_token",
        lambda *args, **kwargs: "new-access-token",
    )
    monkeypatch.setattr(
        "app.modules.auth.service.create_refresh_token",
        lambda user_id: "new-refresh-token",
    )

    result = await service.refresh_user_session(
        "old-refresh-token"
    )

    assert result is None
    repository.rotate_session.assert_awaited_once()


@pytest.mark.asyncio
async def test_refresh_user_session_rejects_inactive_user(
    monkeypatch,
):
    from datetime import timedelta

    old_session = SimpleNamespace(
        user_id=1,
        refresh_token_jti="old-jti",
        ip_address="127.0.0.1",
        user_agent="TestAgent/1.0",
        device_name="Test Browser on Test OS",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        revoked_at=None,
    )

    inactive_user = SimpleNamespace(
        id=1,
        is_active=False,
        token_version=0,
    )

    repository = SimpleNamespace(
        get_session_by_jti=AsyncMock(return_value=old_session),
        get_by_id=AsyncMock(return_value=inactive_user),
        rotate_session=AsyncMock(),
    )

    service = UserService(repository)

    monkeypatch.setattr(
        "app.modules.auth.service.decode_refresh_token",
        lambda token: {
            "jti": "old-jti",
            "sub": "1",
        },
    )

    result = await service.refresh_user_session(
        "old-refresh-token"
    )

    assert result is None

    repository.get_by_id.assert_awaited_once_with(1)
    repository.rotate_session.assert_not_awaited()


@pytest.mark.asyncio
async def test_refresh_user_session_rejects_missing_user(
    monkeypatch,
):
    from datetime import timedelta

    old_session = SimpleNamespace(
        user_id=1,
        refresh_token_jti="old-jti",
        ip_address="127.0.0.1",
        user_agent="TestAgent/1.0",
        device_name="Test Browser on Test OS",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        revoked_at=None,
    )

    repository = SimpleNamespace(
        get_session_by_jti=AsyncMock(return_value=old_session),
        get_by_id=AsyncMock(return_value=None),
        rotate_session=AsyncMock(),
    )

    service = UserService(repository)

    monkeypatch.setattr(
        "app.modules.auth.service.decode_refresh_token",
        lambda token: {
            "jti": "old-jti",
            "sub": "1",
        },
    )

    result = await service.refresh_user_session(
        "old-refresh-token"
    )

    assert result is None

    repository.get_by_id.assert_awaited_once_with(1)
    repository.rotate_session.assert_not_awaited()


@pytest.mark.asyncio
async def test_logout_user_session_success(monkeypatch):
    from datetime import timedelta

    session = SimpleNamespace(
        user_id=1,
        refresh_token_jti="logout-jti",
        session_family_id="device-session",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        revoked_at=None,
    )

    repository = SimpleNamespace(
        get_session_by_jti=AsyncMock(return_value=session),
        revoke_session_family=AsyncMock(return_value=True),
    )

    service = UserService(repository)

    monkeypatch.setattr(
        "app.modules.auth.service.decode_refresh_token",
        lambda token: {
            "jti": "logout-jti",
            "sub": "1",
        },
    )

    result = await service.logout_user_session(
        "valid-refresh-token"
    )

    assert result is True

    repository.get_session_by_jti.assert_awaited_once_with(
        "logout-jti"
    )
    repository.revoke_session_family.assert_awaited_once_with(1, "device-session")


@pytest.mark.asyncio
async def test_logout_user_session_rejects_invalid_token(monkeypatch):
    repository = SimpleNamespace(
        get_session_by_jti=AsyncMock(),
        revoke_session_family=AsyncMock(),
    )

    service = UserService(repository)

    monkeypatch.setattr(
        "app.modules.auth.service.decode_refresh_token",
        lambda token: None,
    )

    result = await service.logout_user_session(
        "invalid-refresh-token"
    )

    assert result is False

    repository.get_session_by_jti.assert_not_awaited()
    repository.revoke_session_family.assert_not_awaited()


@pytest.mark.asyncio
async def test_logout_user_session_rejects_user_id_mismatch(
    monkeypatch,
):
    from datetime import timedelta

    session = SimpleNamespace(
        user_id=2,
        refresh_token_jti="mismatch-jti",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        revoked_at=None,
    )

    repository = SimpleNamespace(
        get_session_by_jti=AsyncMock(return_value=session),
        revoke_session_family=AsyncMock(),
    )

    service = UserService(repository)

    monkeypatch.setattr(
        "app.modules.auth.service.decode_refresh_token",
        lambda token: {
            "jti": "mismatch-jti",
            "sub": "1",
        },
    )

    result = await service.logout_user_session(
        "valid-refresh-token"
    )

    assert result is False

    repository.get_session_by_jti.assert_awaited_once_with(
        "mismatch-jti"
    )
    repository.revoke_session_family.assert_not_awaited()


@pytest.mark.asyncio
async def test_logout_user_session_revokes_family_of_rotated_token(
    monkeypatch,
):
    from datetime import timedelta

    session = SimpleNamespace(
        user_id=1,
        refresh_token_jti="already-revoked-jti",
        session_family_id="device-session",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        revoked_at=datetime.now(timezone.utc),
    )

    repository = SimpleNamespace(
        get_session_by_jti=AsyncMock(return_value=session),
        revoke_session_family=AsyncMock(return_value=True),
    )

    service = UserService(repository)

    monkeypatch.setattr(
        "app.modules.auth.service.decode_refresh_token",
        lambda token: {
            "jti": "already-revoked-jti",
            "sub": "1",
        },
    )

    result = await service.logout_user_session(
        "previously-used-refresh-token"
    )

    assert result is True

    repository.get_session_by_jti.assert_awaited_once_with(
        "already-revoked-jti"
    )
    repository.revoke_session_family.assert_awaited_once_with(1, "device-session")


@pytest.mark.asyncio
async def test_revocation_rejects_access_from_one_device_only():
    engine = create_engine("sqlite://")
    try:
        Base.metadata.create_all(engine)
        now = datetime.now(timezone.utc)
        first_device = "a" * 36
        second_device = "b" * 36
        with Session(engine) as db:
            db.add(Users(id=1, name="User", email="user@example.com", password_hash="unused"))
            for family_id, refresh_jti, revoked_at in (
                (first_device, "old-jti", now),
                (first_device, "new-jti", None),
                (second_device, "other-device-jti", None),
            ):
                db.add(UserSession(
                    user_id=1, session_family_id=family_id, refresh_token_jti=refresh_jti,
                    expires_at=now + timedelta(hours=1), revoked_at=revoked_at,
                ))
            db.commit()
            async_db = SimpleNamespace(
                execute=AsyncMock(side_effect=db.execute),
                commit=AsyncMock(side_effect=db.commit),
            )
            first_token = create_access_token(1, 0, first_device)
            second_token = create_access_token(1, 0, second_device)
            assert (await get_current_user(token=first_token, db=async_db)).id == 1

            repository = UserRepository(async_db)
            assert await repository.revoke_session_family(1, first_device)
            assert await repository.revoke_session_family(1, first_device)
            with pytest.raises(HTTPException) as denied:
                await get_current_user(token=first_token, db=async_db)
            assert denied.value.status_code == 401
            assert (await get_current_user(token=second_token, db=async_db)).id == 1
    finally:
        engine.dispose()


@pytest.mark.asyncio
async def test_get_all_users_returns_paginated_result():
    users = [
        SimpleNamespace(id=11, name="User 11"),
        SimpleNamespace(id=12, name="User 12"),
    ]

    repository = SimpleNamespace(
        get_all=AsyncMock(return_value=(users, 22)),
    )

    service = UserService(repository)

    result = await service.get_all_users(page=2, limit=10)

    assert result == {
        "items": users,
        "page": 2,
        "limit": 10,
        "total": 22,
        "pages": 3,
    }

    repository.get_all.assert_awaited_once_with(
        limit=10,
        offset=10,
        filters=None,
    )


@pytest.mark.asyncio
async def test_get_user_by_id_returns_user():
    user = SimpleNamespace(
        id=5,
        name="Test User",
        email="test@example.com",
    )

    repository = SimpleNamespace(
        get_by_id=AsyncMock(return_value=user),
    )

    service = UserService(repository)

    result = await service.get_user_by_id(user_id=5)

    assert result is user

    repository.get_by_id.assert_awaited_once_with(5)


@pytest.mark.asyncio
async def test_create_user_success(monkeypatch):
    from types import SimpleNamespace

    user_data = UserCreate(
        name=" Test User ",
        email="Test.User@GMAIL.COM",
        password="StrongPassword123!",
        phone="98765-43210",
    )

    created_user = SimpleNamespace(
        id=1,
        name=user_data.name,
        email=user_data.email,
        role="field_representative",
        phone=user_data.phone,
    )

    repository = SimpleNamespace(
        email_exists=AsyncMock(return_value=False),
        create=AsyncMock(return_value=created_user),
    )

    service = UserService(repository)

    async def fake_hash_password(password):
        assert password == user_data.password
        return "hashed-password"

    monkeypatch.setattr(
        "app.modules.auth.service.hash_password",
        fake_hash_password,
    )

    result = await service.create_user(user_data)

    assert result is created_user

    repository.email_exists.assert_awaited_once_with(
        "test.user@gmail.com"
    )
    repository.create.assert_awaited_once()

    created_model = repository.create.await_args.args[0]

    assert created_model.name == "Test User"
    assert created_model.email == "test.user@gmail.com"
    assert created_model.password_hash == "hashed-password"
    assert created_model.role == "field_representative"
    assert created_model.phone == "+919876543210"

@pytest.mark.asyncio
async def test_create_user_rejects_duplicate_email(monkeypatch):
    user_data = SimpleNamespace(
        name="Another User",
        email="test@example.com",
        password="StrongPassword123!",
        phone="9876543210",
    )

    repository = SimpleNamespace(
        email_exists=AsyncMock(return_value=True),
        create=AsyncMock(),
    )

    service = UserService(repository)

    hash_password_mock = AsyncMock(
        return_value="hashed-password",
    )

    monkeypatch.setattr(
        "app.modules.auth.service.hash_password",
        hash_password_mock,
    )

    result = await service.create_user(user_data)

    assert result is None

    repository.email_exists.assert_awaited_once_with(
        "test@example.com"
    )
    hash_password_mock.assert_not_awaited()
    repository.create.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("enabled", "email", "status_code", "service_calls"),
    [
        (None, "test.user@gmail.com", 403, 0),
        (True, "Bootstrap@GMAIL.COM", 409, 0),
        (True, "test.user@gmail.com", 409, 1),
        (True, "test@example.com", 422, 0),
        (True, "test@gmail.com.example.org", 422, 0),
        (True, "gmail.comraju@gmail.com", 422, 0),
        (True, "test_user@gmail.com", 422, 0),
        (True, "test+tag@gmail.com", 422, 0),
        (True, "test@gmail.com", 422, 0),
        (True, "postmaster@gmail.com", 422, 0),
    ],
)
async def test_registration_policy_and_conflict(
    monkeypatch, enabled, email, status_code, service_calls
):
    monkeypatch.setattr(
        "app.api.v1.auth.settings",
        SimpleNamespace(
            APP_ENV="production",
            ALLOW_PUBLIC_REGISTRATION=enabled,
            INITIAL_ADMIN_EMAIL="bootstrap@gmail.com",
        ),
    )
    create_user = AsyncMock(return_value=None)
    app = FastAPI()
    app.include_router(auth_router)
    app.dependency_overrides[get_user_service] = lambda: SimpleNamespace(
        create_user=create_user,
    )

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/auth/register",
            json={"email": email, "name": "Test User", "password": "StrongPass123!", "phone": "+919876543210"},
        )

    assert response.status_code == status_code
    assert create_user.await_count == service_calls


# ---------------------------------------------------------
# Additional UserService tests
# ---------------------------------------------------------

ACTIVE_ADMIN = SimpleNamespace(id=2, role="admin", is_active=True)

@pytest.mark.asyncio
async def test_update_user_role_returns_none_when_user_missing():
    repository = SimpleNamespace(
        get_by_id=AsyncMock(side_effect=[ACTIVE_ADMIN, None]),
        lock_role_changes=AsyncMock(),
        count_active_admins=AsyncMock(),
        db=SimpleNamespace(
            commit=AsyncMock(),
            refresh=AsyncMock(),
        ),
    )
    service = UserService(repository)

    result = await service.update_user_role(
        user_id=999,
        role=UserRole.FIELD_REPRESENTATIVE,
        actor_id=ACTIVE_ADMIN.id,
    )

    assert result is None
    repository.lock_role_changes.assert_awaited_once()
    assert repository.get_by_id.await_args.args == (999,)
    repository.count_active_admins.assert_not_awaited()
    repository.db.commit.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_user_role_updates_role_and_commits():
    user = SimpleNamespace(
        id=1,
        role="field_representative",
        is_active=True,
        is_protected_admin=False,
    )
    repository = SimpleNamespace(
        get_by_id=AsyncMock(side_effect=[ACTIVE_ADMIN, user]),
        lock_role_changes=AsyncMock(),
        count_active_admins=AsyncMock(),
        db=SimpleNamespace(
            commit=AsyncMock(),
            refresh=AsyncMock(),
        ),
    )
    service = UserService(repository)

    result = await service.update_user_role(
        user_id=1,
        role=UserRole.SALES_MANAGER,
        actor_id=ACTIVE_ADMIN.id,
    )

    assert result is user
    assert user.role == UserRole.SALES_MANAGER.value
    repository.db.commit.assert_awaited_once()
    repository.db.refresh.assert_awaited_once_with(user)
    repository.count_active_admins.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_user_role_protects_last_active_admin():
    admin = SimpleNamespace(
        id=1,
        role="admin",
        is_active=True,
        is_protected_admin=False,
    )
    repository = SimpleNamespace(
        get_by_id=AsyncMock(side_effect=[ACTIVE_ADMIN, admin]),
        lock_role_changes=AsyncMock(),
        count_active_admins=AsyncMock(return_value=1),
        db=SimpleNamespace(
            commit=AsyncMock(),
            refresh=AsyncMock(),
        ),
    )
    service = UserService(repository)

    with pytest.raises(
        ValueError,
        match="Cannot remove the last active admin",
    ):
        await service.update_user_role(
            user_id=1,
            role=UserRole.FIELD_REPRESENTATIVE,
            actor_id=ACTIVE_ADMIN.id,
        )

    assert admin.role == "admin"
    repository.db.commit.assert_not_awaited()
    repository.db.refresh.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_user_role_allows_removing_admin_when_another_exists():
    admin = SimpleNamespace(
        id=1,
        role="admin",
        is_active=True,
        is_protected_admin=False,
    )
    repository = SimpleNamespace(
        get_by_id=AsyncMock(side_effect=[ACTIVE_ADMIN, admin]),
        lock_role_changes=AsyncMock(),
        count_active_admins=AsyncMock(return_value=2),
        db=SimpleNamespace(
            commit=AsyncMock(),
            refresh=AsyncMock(),
        ),
    )
    service = UserService(repository)

    result = await service.update_user_role(
        user_id=1,
        role=UserRole.FIELD_REPRESENTATIVE,
        actor_id=ACTIVE_ADMIN.id,
    )

    assert result is admin
    assert admin.role == "field_representative"
    repository.count_active_admins.assert_awaited_once()
    repository.db.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_update_user_data_returns_none_when_user_missing():
    repository = SimpleNamespace(
        get_by_id=AsyncMock(return_value=None),
        update_user=AsyncMock(),
    )
    service = UserService(repository)

    result = await service.update_user_data(
        user_id=999,
        update_data={"name": "Updated Name"},
    )

    assert result is None
    repository.update_user.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_user_data_delegates_to_repository():
    user = SimpleNamespace(id=1, name="Old Name")
    updated_user = SimpleNamespace(id=1, name="Updated Name")
    update_data = {"name": "Updated Name"}

    repository = SimpleNamespace(
        get_by_id=AsyncMock(return_value=user),
        update_user=AsyncMock(return_value=updated_user),
    )
    service = UserService(repository)

    result = await service.update_user_data(
        user_id=1,
        update_data=update_data,
    )

    assert result is updated_user
    repository.update_user.assert_awaited_once_with(
        user,
        update_data,
    )


@pytest.mark.asyncio
async def test_change_password_rejects_wrong_current_password(
    monkeypatch,
):
    user = SimpleNamespace(
        id=1,
        password_hash="existing-hash",
    )
    repository = SimpleNamespace(
        update_password_and_revoke_sessions=AsyncMock(),
    )
    service = UserService(repository)

    verify_mock = AsyncMock(return_value=False)
    hash_mock = AsyncMock(return_value="new-hash")

    monkeypatch.setattr(
        "app.modules.auth.service.verify_password",
        verify_mock,
    )
    monkeypatch.setattr(
        "app.modules.auth.service.hash_password",
        hash_mock,
    )

    result = await service.change_password(
        user=user,
        current_password="wrong-password",
        new_password="NewStrongPassword123!",
    )

    assert result is False
    verify_mock.assert_awaited_once_with(
        "wrong-password",
        "existing-hash",
    )
    hash_mock.assert_not_awaited()
    repository.update_password_and_revoke_sessions.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("updated", [True, False])
async def test_change_password_hashes_new_password_and_revokes_sessions(
    monkeypatch,
    updated,
):
    user = SimpleNamespace(
        id=1,
        password_hash="old-hash",
    )
    repository = SimpleNamespace(
        update_password_and_revoke_sessions=AsyncMock(return_value=updated),
    )
    service = UserService(repository)

    verify_mock = AsyncMock(return_value=True)
    hash_mock = AsyncMock(return_value="new-hash")

    monkeypatch.setattr(
        "app.modules.auth.service.verify_password",
        verify_mock,
    )
    monkeypatch.setattr(
        "app.modules.auth.service.hash_password",
        hash_mock,
    )

    result = await service.change_password(
        user=user,
        current_password="OldPassword123!",
        new_password="NewStrongPassword123!",
    )

    assert result is updated
    hash_mock.assert_awaited_once_with(
        "NewStrongPassword123!",
    )
    repository.update_password_and_revoke_sessions.assert_awaited_once_with(
        user=user,
        password_hash="new-hash",
    )


@pytest.mark.asyncio
async def test_login_user_raises_when_new_refresh_token_cannot_be_decoded(
    monkeypatch,
):
    user = SimpleNamespace(
        id=1,
        password_hash="existing-hash",
        is_active=True,
        token_version=0,
    )
    repository = SimpleNamespace(
        get_by_email=AsyncMock(return_value=user),
        create_session=AsyncMock(),
    )
    service = UserService(repository)

    monkeypatch.setattr(
        "app.modules.auth.service.verify_password",
        AsyncMock(return_value=True),
    )
    monkeypatch.setattr(
        "app.modules.auth.service.create_access_token",
        lambda *args, **kwargs: "access-token",
    )
    monkeypatch.setattr(
        "app.modules.auth.service.create_refresh_token",
        lambda user_id: "refresh-token",
    )
    monkeypatch.setattr(
        "app.modules.auth.service.decode_refresh_token",
        lambda token: None,
    )

    with pytest.raises(
        RuntimeError,
        match="Failed to decode newly created refresh token",
    ):
        await service.login_user(
            email="test@example.com",
            password="CorrectPassword123!",
        )

    repository.create_session.assert_not_awaited()


@pytest.mark.asyncio
async def test_refresh_user_session_raises_when_new_token_cannot_be_decoded(
    monkeypatch,
):
    now = datetime.now(timezone.utc)
    session = SimpleNamespace(
        user_id=1,
        revoked_at=None,
        expires_at=now.replace(year=now.year + 1),
        ip_address="127.0.0.1",
        user_agent="Test Browser",
        device_name="Test Browser on Test OS",
    )
    user = SimpleNamespace(
        id=1,
        is_active=True,
        token_version=0,
    )
    repository = SimpleNamespace(
        get_session_by_jti=AsyncMock(return_value=session),
        get_by_id=AsyncMock(return_value=user),
        rotate_session=AsyncMock(),
    )
    service = UserService(repository)

    def decode_token(token):
        if token == "old-refresh-token":
            return {"jti": "old-jti", "sub": "1"}
        return None

    monkeypatch.setattr(
        "app.modules.auth.service.decode_refresh_token",
        decode_token,
    )
    monkeypatch.setattr(
        "app.modules.auth.service.create_access_token",
        lambda *args, **kwargs: "new-access-token",
    )
    monkeypatch.setattr(
        "app.modules.auth.service.create_refresh_token",
        lambda user_id: "new-refresh-token",
    )

    with pytest.raises(
        RuntimeError,
        match="Failed to decode newly created refresh token",
    ):
        await service.refresh_user_session("old-refresh-token")

    repository.rotate_session.assert_not_awaited()
@pytest.mark.parametrize("origins", [[], ["*"], ["http://crm.example.org"],
                                    ["https://crm.example.org/path"]])
def test_production_requires_explicit_https_cors_origins(origins):
    from app.core.config import Settings
    with pytest.raises(ValueError, match="CORS"):
        Settings(_env_file=None, APP_ENV="production", APP_NAME="CRM",
                 API_BASE_URL="https://api.example.org", DATABASE_URL="postgresql+asyncpg://localhost/crm",
                 JWT_SECRET_KEY="a" * 32, JWT_REFRESH_SECRET_KEY="b" * 32,
                 CORS_ALLOWED_ORIGINS=origins)
    assert Settings(_env_file=None, APP_ENV="production", APP_NAME="CRM",
                    API_BASE_URL="https://api.example.org", DATABASE_URL="postgresql+asyncpg://localhost/crm",
                    JWT_SECRET_KEY="a" * 32, JWT_REFRESH_SECRET_KEY="b" * 32,
                    CORS_ALLOWED_ORIGINS=["https://crm.example.org"]).APP_ENV == "production"


@pytest.mark.parametrize("password,accepted", [("Short123!", False), ("LongEnough123!", True)])
def test_password_length_policy_applies_to_all_flows(password, accepted):
    from app.modules.auth.schemas import ChangePasswordRequest, ResetPassword, UserCreate
    candidates = [
        (UserCreate, {"name": "Test User", "email": "test.user@gmail.com", "password": password,
                      "phone": "+919876543210"}),
        (ChangePasswordRequest, {"current_password": "previous", "new_password": password,
                                 "confirm_password": password}),
        (ResetPassword, {"token": "t" * 43, "new_password": password}),
    ]
    for schema, data in candidates:
        if accepted:
            assert schema.model_validate(data)
        else:
            with pytest.raises(ValueError, match="12"):
                schema.model_validate(data)


def test_jwt_decoders_enforce_expiry_claims_and_token_type():
    import jwt
    from app.core.security import create_refresh_token, decode_access_token, decode_refresh_token, settings
    from uuid import uuid4

    access = create_access_token(1, 0, str(uuid4()))
    refresh = create_refresh_token(1)
    assert decode_access_token(refresh) is None
    assert decode_refresh_token(access) is None
    for token, decoder, key in (
        (access, decode_access_token, settings.JWT_SECRET_KEY),
        (refresh, decode_refresh_token, settings.JWT_REFRESH_SECRET_KEY),
    ):
        claims = decoder(token)
        assert claims is not None and claims["sub"] == "1"
        assert decoder(jwt.encode({**claims, "exp": 1}, key, algorithm="HS256")) is None
        claims.pop("jti")
        assert decoder(jwt.encode(claims, key, algorithm="HS256")) is None

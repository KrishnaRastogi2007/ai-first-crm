from hashlib import sha256

from datetime import datetime, timezone
from fastapi import HTTPException

from ua_parser import parse

from app.core.authorization import Permission, has_permission
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
    hash_password,
    verify_password,
)
from app.modules.auth.models import UserSession, Users
from app.modules.auth.repository import UserRepository
from app.modules.auth.schemas import UserCreate, UserRole, UserSearch

# Generated with the same Argon2 settings used for new accounts.
DUMMY_PASSWORD_HASH = (
    "$argon2id$v=19$m=65536,t=3,p=4$VWhwMxGWLxGb6eAQYSSwoA"
    "$G9l12af3eKukaArn256wCoI+k7KCaYl//1YkF7CYezI"
)


def get_device_name(
    user_agent: str | None,
    sec_ch_ua: str | None = None,
) -> str | None:
    if not user_agent:
        return None

    result = parse(user_agent[:500])

    browser = (
        result.user_agent.family
        if result.user_agent
        else "Unknown Browser"
    )

    operating_system = (
        result.os.family
        if result.os
        else "Unknown OS"
    )

    # Client Hints se available browser brands parse karo.
    if sec_ch_ua:
        brands = [
            part.split(";")[0].strip().strip('"')
            for part in sec_ch_ua.split(",")
            if part.strip()
        ]

        detected_brands = [
            brand
            for brand in brands
            if brand and not brand.lower().startswith("not")
        ]

        if detected_brands:
            browser = detected_brands[0]

    return f"{browser} on {operating_system}"


class UserService:
    def __init__(self, repository: UserRepository):
        self.repository = repository

    async def get_all_users(self, page: int, limit: int, filters: UserSearch | None = None):
        offset = (page - 1) * limit

        items, total = await self.repository.get_all(
            limit=limit,
            offset=offset,
            filters=filters,
        )

        pages = (total + limit - 1) // limit

        return {
            "items": items,
            "page": page,
            "limit": limit,
            "total": total,
            "pages": pages,
        }

    async def get_user_by_id(self, user_id: int):
        return await self.repository.get_by_id(user_id)

    async def create_user(self, user_data: UserCreate):
        if await self.repository.email_exists(user_data.email):
            return None

        hashed_password = await hash_password(user_data.password)

        user = Users(
            name=user_data.name,
            email=user_data.email,
            password_hash=hashed_password,
            role="field_representative",
            phone=user_data.phone,
        )

        return await self.repository.create(user)

    async def login_user(
        self,
        email: str,
        password: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
        sec_ch_ua: str | None = None,
    ):
        email = email.strip()
        user = await self.repository.get_by_email(email)

        password_valid = await verify_password(
            password,
            user.password_hash if user is not None else DUMMY_PASSWORD_HASH,
        )

        if user is None or not password_valid or not user.is_active:
            return None

        refresh_token = create_refresh_token(user.id)

        payload = decode_refresh_token(refresh_token)

        if payload is None:
            raise RuntimeError(
                "Failed to decode newly created refresh token"
            )

        expires_at = datetime.fromtimestamp(
            payload["exp"],
            tz=timezone.utc,
        )

        user_session = UserSession(
            user_id=user.id,
            refresh_token_jti=payload["jti"],
            session_family_id=payload["jti"],
            ip_address=ip_address,
            user_agent=user_agent,
            device_name=get_device_name(
                user_agent,
                sec_ch_ua,
            ),
            expires_at=expires_at,
        )

        created = await self.repository.create_session(
            user_session,
            expected_token_version=user.token_version,
        )
        if not created:
            return None

        return {
            "access_token": create_access_token(
                user.id, user.token_version, user_session.session_family_id
            ),
            "refresh_token": refresh_token,
            "token_type": "bearer",
        }

    async def refresh_user_session(self, refresh_token: str):
        payload = decode_refresh_token(refresh_token)

        if payload is None:
            return None

        jti = payload.get("jti")
        subject = payload.get("sub")

        if not jti or not subject:
            return None

        try:
            user_id = int(subject)
        except (TypeError, ValueError):
            return None

        session = await self.repository.get_session_by_jti(jti)

        if session is None:
            return None

        now = datetime.now(timezone.utc)

        if (
            session.user_id != user_id
            or session.expires_at <= now
        ):
            return None

        if session.revoked_at is not None:
            if getattr(session, "last_used_at", None) is not None:
                await self.repository.revoke_session_family(user_id, session.session_family_id)
            return None

        user = await self.repository.get_by_id(user_id)

        if user is None or not user.is_active:
            return None

        new_refresh_token = create_refresh_token(user.id)

        new_payload = decode_refresh_token(new_refresh_token)

        if new_payload is None:
            raise RuntimeError(
                "Failed to decode newly created refresh token"
            )

        new_expires_at = datetime.fromtimestamp(
            new_payload["exp"],
            tz=timezone.utc,
        )

        new_session = UserSession(
            user_id=user.id,
            refresh_token_jti=new_payload["jti"],
            session_family_id=session.session_family_id,
            ip_address=session.ip_address,
            user_agent=session.user_agent,
            device_name=session.device_name,
            expires_at=new_expires_at,
        )

        rotated = await self.repository.rotate_session(
            old_jti=jti,
            user_id=user.id,
            new_session=new_session,
            expected_token_version=user.token_version,
        )

        if not rotated:
            return None

        return {
            "access_token": create_access_token(
                user.id, user.token_version, new_session.session_family_id
            ),
            "refresh_token": new_refresh_token,
            "token_type": "bearer",
        }

    async def update_user_role(
        self,
        user_id: int,
        role: UserRole,
        actor_id: int,
    ):
        await self.repository.lock_role_changes()
        actor = await self.repository.get_by_id(actor_id, fresh=True)
        if (
            actor is None
            or not actor.is_active
            or not has_permission(actor.role, Permission.USERS_MANAGE)
            or actor_id == user_id
        ):
            raise PermissionError("You cannot change this user's role.")

        user = await self.repository.get_by_id(user_id, for_update=True)

        if user is None:
            return None
        if user.is_protected_admin:
            raise PermissionError("The protected initial administrator cannot change role.")

        if user.is_active and user.role == "admin" and role.value != "admin":
            active_admins = (
                await self.repository.count_active_admins()
            )

            if active_admins <= 1:
                raise ValueError(
                    "Cannot remove the last active admin"
                )

        user.role = role.value

        await self.repository.db.commit()
        await self.repository.db.refresh(user)

        return user

    async def _manageable_account(self, user_id: int, actor_id: int):
        await self.repository.lock_role_changes()
        actor = await self.repository.get_by_id(actor_id, fresh=True)
        if actor is None or not actor.is_active or actor.role != "admin" or user_id == actor_id:
            raise HTTPException(403, "You cannot manage this account")
        target = await self.repository.get_by_id(user_id, for_update=True)
        if target is None:
            raise HTTPException(404, "User not found")
        if target.is_protected_admin:
            raise HTTPException(403, "The initial administrator account is protected.")
        return target

    async def set_user_active(self, user_id: int, active: bool, actor_id: int):
        target = await self._manageable_account(user_id, actor_id)
        if target.is_active == active:
            return
        target.is_active = active
        target.token_version += 1
        if not active:
            await self.repository.revoke_user_devices(user_id)
        await self.repository.db.commit()

    async def delete_user(self, user_id: int, actor_id: int, *, delete_active: bool = False):
        target = await self._manageable_account(user_id, actor_id)
        if target.is_active and not delete_active:
            raise HTTPException(409, "Deactivate the account before deleting it")
        if await self.repository.has_crm_records(user_id):
            raise HTTPException(409, "This account has CRM records. Keep it deactivated to preserve its history.")
        await self.repository.delete_account(target, actor_id)

    async def update_user_data(
        self,
        user_id: int,
        update_data: dict,
    ):
        user = await self.repository.get_by_id(user_id)

        if user is None:
            return None

        return await self.repository.update_user(
            user,
            update_data,
        )

    async def change_password(
        self,
        user: Users,
        current_password: str,
        new_password: str,
    ) -> bool:
        password_valid = await verify_password(
            current_password,
            user.password_hash,
        )

        if not password_valid:
            return False

        new_password_hash = await hash_password(new_password)

        return await self.repository.update_password_and_revoke_sessions(
            user=user,
            password_hash=new_password_hash,
        )

    async def logout_user_session(
        self,
        refresh_token: str,
    ) -> bool:
        payload = decode_refresh_token(refresh_token)

        if payload is None:
            return False

        jti = payload.get("jti")
        subject = payload.get("sub")

        if not jti or not subject:
            return False

        try:
            user_id = int(subject)
        except (TypeError, ValueError):
            return False

        session = await self.repository.get_session_by_jti(jti)

        if session is None or session.user_id != user_id:
            return False

        now = datetime.now(timezone.utc)

        if session.expires_at <= now:
            return False

        return await self.repository.revoke_session_family(
            user_id, session.session_family_id,
        )

    async def queue_password_reset(self, email: str) -> None:
        user = await self.repository.get_by_email(email)
        if user is not None and user.is_active:
            await self.repository.enqueue_reset(user)

    async def reset_token_lifetime(self, token: str) -> float | None:
        return await self.repository.reset_token_lifetime(sha256(token.encode()).hexdigest())

    async def reset_password(self, token: str, new_password: str) -> bool:
        row = await self.repository.consume_reset_token(sha256(token.encode()).hexdigest())
        if row is None:
            return False
        user = await self.repository.get_by_id(row.user_id)
        if user is None or not user.is_active or user.token_version != row.token_version:
            return False
        return await self.repository.update_password_and_revoke_sessions(user, await hash_password(new_password))

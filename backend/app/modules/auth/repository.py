from datetime import datetime, timezone
import re

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.audit.repository import audit_change
from app.modules.auth.models import Users, UserSession
from app.modules.auth.schemas import UserSearch

USER_ROLE_CHANGE_LOCK = 0x43524D01


class UserRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_all(self, limit: int, offset: int, filters: UserSearch | None = None):
        conditions = []
        if filters is not None:
            for field in ("name", "email"):
                value = (getattr(filters, field) or "").strip()
                if value:
                    conditions.append(getattr(Users, field).icontains(value, autoescape=True))
            if filters.phone is not None:
                digits = re.sub(r"[^0-9]", "", filters.phone)
                saved_digits = func.regexp_replace(Users.phone, "[^0-9]", "", "g")
                conditions.append(saved_digits.contains(digits, autoescape=True))
            if filters.user_id is not None:
                conditions.append(Users.id == filters.user_id)
            if filters.role is not None:
                conditions.append(Users.role == filters.role.value)
            if filters.is_active is not None:
                conditions.append(Users.is_active.is_(filters.is_active))

        result = await self.db.execute(
            select(Users)
            .where(*conditions)
            .order_by(Users.id)
            .offset(offset)
            .limit(limit)
        )

        items = result.scalars().all()

        count_result = await self.db.execute(
            select(func.count()).select_from(Users).where(*conditions)
        )

        total = count_result.scalar_one()

        return items, total

    async def get_by_id(
        self, user_id: int, *, fresh: bool = False, for_update: bool = False,
    ) -> Users | None:
        query = select(Users).where(Users.id == user_id)
        if for_update:
            query = query.with_for_update()
        if fresh or for_update:
            query = query.execution_options(populate_existing=True)
        result = await self.db.execute(query)

        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> Users | None:
        result = await self.db.execute(
            select(Users).where(func.lower(Users.email) == email.lower())
        )

        return result.scalar_one_or_none()

    async def email_exists(self, email: str) -> bool:
        result = await self.db.execute(
            select(Users.id).where(func.lower(Users.email) == email).limit(1)
        )
        return result.scalar_one_or_none() is not None

    async def count_active_admins(self) -> int:
        result = await self.db.execute(
            select(func.count())
            .select_from(Users)
            .where(
                Users.role == "admin",
                Users.is_active.is_(True),
            )
        )

        return result.scalar_one()

    async def lock_role_changes(self) -> None:
        await self.db.execute(select(func.pg_advisory_xact_lock(USER_ROLE_CHANGE_LOCK)))

    async def has_crm_records(self, user_id: int) -> bool:
        return bool(await self.db.scalar(text("""
            SELECT EXISTS(SELECT 1 FROM hcps WHERE assigned_to=:id)
                OR EXISTS(SELECT 1 FROM interactions WHERE user_id=:id)
                OR EXISTS(SELECT 1 FROM followups WHERE assigned_to=:id)
                OR EXISTS(SELECT 1 FROM communication_activities WHERE actor_id=:id)
                OR EXISTS(SELECT 1 FROM voice_drafts WHERE owner_id=:id)
                OR EXISTS(SELECT 1 FROM interaction_reviews WHERE reviewer_id=:id)
        """), {"id": user_id}))

    async def revoke_user_devices(self, user_id: int):
        await self.db.execute(update(UserSession).where(
            UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
        ).values(revoked_at=datetime.now(timezone.utc)))

    async def delete_account(self, user: Users, actor_id: int):
        await audit_change(self.db, actor_id, "users", user.id, "DELETE", {"role": user.role}, {"role": None})
        await self.db.delete(user)
        await self.db.commit()

    async def create(self, user: Users) -> Users | None:
        try:
            result = await self.db.execute(
                insert(Users)
                .values(
                    name=user.name,
                    email=user.email,
                    password_hash=user.password_hash,
                    role=user.role,
                    phone=user.phone,
                )
                .on_conflict_do_nothing()
                .returning(Users)
            )
            created_user = result.scalar_one_or_none()
            await self.db.commit()
            return created_user

        except Exception:
            await self.db.rollback()
            raise

    async def update_user(
        self,
        user: Users,
        update_data: dict,
    ) -> Users:
        try:
            for field, value in update_data.items():
                setattr(user, field, value)

            await self.db.commit()
            await self.db.refresh(user)
            return user

        except Exception:
            await self.db.rollback()
            raise

    async def update_password(
        self,
        user: Users,
        password_hash: str,
    ) -> Users:
        try:
            user.password_hash = password_hash

            await self.db.commit()
            await self.db.refresh(user)
            return user

        except Exception:
            await self.db.rollback()
            raise

    async def _lock_active_user_version(self, user_id: int) -> int | None:
        # Lock the user before touching sessions in every credential write.
        result = await self.db.execute(
            select(Users.token_version)
            .where(Users.id == user_id, Users.is_active.is_(True))
            .with_for_update()
        )
        return result.scalar_one_or_none()

    async def create_session(
        self,
        session: UserSession,
        expected_token_version: int,
    ) -> bool:
        try:
            version = await self._lock_active_user_version(session.user_id)
            if version != expected_token_version:
                await self.db.rollback()
                return False

            self.db.add(session)
            await self.db.commit()
            return True

        except Exception:
            await self.db.rollback()
            raise

    async def get_session_by_jti(
        self,
        jti: str,
    ) -> UserSession | None:
        result = await self.db.execute(
            select(UserSession).where(
                UserSession.refresh_token_jti == jti
            )
        )

        return result.scalar_one_or_none()

    async def has_active_session(self, user_id: int, session_family_id: str) -> bool:
        result = await self.db.execute(
            select(UserSession.id).where(
                UserSession.user_id == user_id,
                UserSession.session_family_id == session_family_id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > datetime.now(timezone.utc),
            )
        )
        return result.scalar_one_or_none() is not None

    async def active_devices(self, user_id: int, current_family: str):
        previous = aliased(UserSession)
        last_refresh = (
            select(func.max(previous.last_used_at))
            .where(previous.user_id == user_id, previous.session_family_id == UserSession.session_family_id)
            .correlate(UserSession)
            .scalar_subquery()
        )
        result = await self.db.execute(
            select(UserSession.id, UserSession.device_name, UserSession.ip_address,
                   UserSession.created_at, last_refresh.label("last_used_at"), UserSession.expires_at,
                   (UserSession.session_family_id == current_family).label("is_current"))
            .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None),
                   UserSession.expires_at > datetime.now(timezone.utc))
            .order_by(UserSession.created_at.desc(), UserSession.id.desc())
        )
        return result.mappings().all()

    async def device_family(self, user_id: int, session_id: int):
        return await self.db.scalar(
            select(UserSession.session_family_id)
            .where(UserSession.id == session_id, UserSession.user_id == user_id)
        )

    async def revoke_session_family(
        self,
        user_id: int,
        session_family_id: str,
    ) -> bool:
        try:
            # Serialize with refresh rotation so logout revokes its replacement too.
            if await self._lock_active_user_version(user_id) is None:
                await self.db.rollback()
                return False
            await self.db.execute(
                update(UserSession)
                .where(
                    UserSession.user_id == user_id,
                    UserSession.session_family_id == session_family_id,
                    UserSession.revoked_at.is_(None),
                )
                .values(revoked_at=datetime.now(timezone.utc))
            )
            await self.db.commit()
            return True

        except Exception:
            await self.db.rollback()
            raise

    async def revoke_all_user_sessions(
        self,
        user_id: int,
    ) -> int:
        try:
            result = await self.db.execute(
                select(UserSession).where(
                    UserSession.user_id == user_id,
                    UserSession.revoked_at.is_(None),
                )
            )

            sessions = result.scalars().all()
            now = datetime.now(timezone.utc)

            for session in sessions:
                session.revoked_at = now

            await self.db.commit()
            return len(sessions)

        except Exception:
            await self.db.rollback()
            raise

    async def update_password_and_revoke_sessions(
        self,
        user: Users,
        password_hash: str,
    ) -> bool:
        try:
            version = await self._lock_active_user_version(user.id)
            if version is None or version != user.token_version:
                await self.db.rollback()
                return False

            user.password_hash = password_hash
            user.token_version = version + 1
            await self.db.execute(
                update(UserSession)
                .where(
                    UserSession.user_id == user.id,
                    UserSession.revoked_at.is_(None),
                )
                .values(revoked_at=datetime.now(timezone.utc))
            )
            await self.db.commit()
            return True

        except Exception:
            await self.db.rollback()
            raise

    async def rotate_session(
        self,
        old_jti: str,
        user_id: int,
        new_session: UserSession,
        expected_token_version: int,
    ) -> bool:
        try:
            version = await self._lock_active_user_version(user_id)
            if version != expected_token_version:
                await self.db.rollback()
                return False

            result = await self.db.execute(
                select(UserSession)
                .where(UserSession.refresh_token_jti == old_jti)
                .with_for_update()
                .execution_options(populate_existing=True)
            )

            old_session = result.scalar_one_or_none()

            if old_session is None:
                await self.db.rollback()
                return False

            now = datetime.now(timezone.utc)

            if (old_session.user_id == user_id and old_session.revoked_at is not None
                    and old_session.last_used_at is not None and old_session.expires_at > now):
                await self.db.execute(update(UserSession).where(
                    UserSession.user_id == user_id,
                    UserSession.session_family_id == old_session.session_family_id,
                    UserSession.revoked_at.is_(None),
                ).values(revoked_at=now))
                await self.db.commit()
                return False

            if (
                old_session.user_id != user_id
                or old_session.revoked_at is not None
                or old_session.expires_at <= now
            ):
                await self.db.rollback()
                return False

            if (
                new_session.user_id != user_id
                or new_session.session_family_id != old_session.session_family_id
            ):
                await self.db.rollback()
                return False

            old_session.last_used_at = now
            old_session.revoked_at = now
            await self.db.flush()

            self.db.add(new_session)

            await self.db.commit()
            return True

        except Exception:
            await self.db.rollback()
            raise

    async def enqueue_reset(self, user: Users):
        await self.db.execute(text("""
            INSERT INTO reset_mail_jobs(user_id, token_version) VALUES (:uid, :version)
            ON CONFLICT (user_id) DO UPDATE SET token_version=excluded.token_version,
            available_at=now(), requested_at=now(), nonce=NULL, attempts=0, failed_at=NULL
        """), {"uid": user.id, "version": user.token_version})
        await self.db.commit()

    async def save_reset_token(self, user: Users, digest: str) -> None:
        await self.db.execute(text("""
            INSERT INTO password_resets(user_id, digest, token_version, expires_at)
            VALUES (:uid, :digest, :version, now() + interval '20 minutes')
            ON CONFLICT (user_id) DO UPDATE SET digest=excluded.digest,
            token_version=excluded.token_version, expires_at=excluded.expires_at
        """), {"uid": user.id, "version": user.token_version, "digest": digest})
        await self.db.flush()

    async def reset_token_lifetime(self, digest: str) -> float | None:
        return await self.db.scalar(text("""
            SELECT extract(epoch FROM (r.expires_at - now()))::double precision
            FROM password_resets r
            JOIN users u ON u.id = r.user_id
            WHERE r.digest = :digest AND r.expires_at > now()
              AND u.is_active AND u.token_version = r.token_version
        """), {"digest": digest})

    async def consume_reset_token(self, digest: str):
        return (await self.db.execute(text("""
            DELETE FROM password_resets WHERE digest=:digest AND expires_at > now()
            RETURNING user_id, token_version
        """), {"digest": digest})).first()

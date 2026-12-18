import asyncio
from sqlalchemy import select
from app.core.config import settings
from pydantic import EmailStr, Field, field_validator
from pydantic_settings import BaseSettings
from app.core.security import hash_password
from app.db.database import SessionLocal
from app.modules.auth.models import Users
from app.modules.auth.repository import UserRepository
from app.modules.auth.schemas import validate_password_rules


class BootstrapSettings(BaseSettings):
    model_config = settings.model_config
    INITIAL_ADMIN_NAME: str = Field(min_length=1)
    INITIAL_ADMIN_EMAIL: EmailStr
    INITIAL_ADMIN_PASSWORD: str = Field(min_length=12, max_length=80)
    validate_password = field_validator("INITIAL_ADMIN_PASSWORD")(validate_password_rules)


async def create_admin():
    bootstrap = BootstrapSettings()
    async with SessionLocal() as session:

        repository = UserRepository(session)
        await repository.lock_role_changes()
        admin_email = bootstrap.INITIAL_ADMIN_EMAIL.lower()
        protected = await session.scalar(select(Users).where(Users.is_protected_admin.is_(True)))
        if protected is not None:
            if protected.email.lower() != admin_email:
                raise SystemExit("A different protected administrator is already configured.")
            print("Protected initial administrator already exists.")
            return

        existing_user = await repository.get_by_email(admin_email)
        if existing_user is not None:
            if existing_user.role != "admin" or not existing_user.is_active:
                raise SystemExit("Bootstrap email is already used by an account that is not an active admin.")
            existing_user.is_protected_admin = True
            await session.commit()
            print("Existing initial administrator protected successfully.")
            return
        if await session.scalar(select(Users.id).where(Users.role == "admin").limit(1)):
            raise SystemExit("Admin already exists. Use the original bootstrap email.")

        admin = Users(
            name=bootstrap.INITIAL_ADMIN_NAME,
            email=admin_email,
            password_hash=await hash_password(
                bootstrap.INITIAL_ADMIN_PASSWORD
            ),
            role="admin",
            is_active=True,
            is_protected_admin=True,
        )

        session.add(admin)

        await session.commit()

        print("Initial admin created successfully.")


if __name__ == "__main__":
    asyncio.run(create_admin())

# python -m app.scripts.create_admin

import asyncio
from sqlalchemy import func, select
from app.core.config import settings
from pydantic import EmailStr, Field, field_validator
from pydantic_settings import BaseSettings
from app.core.security import hash_password
from app.db.database import SessionLocal
from app.modules.auth.models import Users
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

        # Check whether an admin already exists
        admin_result = await session.execute(
            select(Users).where(Users.role == "admin").limit(1)
        )

        existing_admin = admin_result.scalar_one_or_none()

        if existing_admin is not None:
            print("Admin already exists.")
            return

        admin_email = bootstrap.INITIAL_ADMIN_EMAIL.lower()
        user_result = await session.execute(
            select(Users).where(
                func.lower(Users.email) == admin_email
            ).limit(1)
        )

        existing_user = user_result.scalar_one_or_none()

        if existing_user is not None:
            raise SystemExit("Bootstrap email is already used by another account.")

        # Create a new admin if bootstrap user does not exist
        admin = Users(
            name=bootstrap.INITIAL_ADMIN_NAME,
            email=admin_email,
            password_hash=await hash_password(
                bootstrap.INITIAL_ADMIN_PASSWORD
            ),
            role="admin",
            is_active=True,
        )

        session.add(admin)

        await session.commit()

        print("Initial admin created successfully.")


if __name__ == "__main__":
    asyncio.run(create_admin())

# python -m app.scripts.create_admin

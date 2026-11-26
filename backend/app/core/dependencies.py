from fastapi import Depends, HTTPException, status
from app.api.middleware.auth import get_current_user
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authorization import Permission, has_permission
from app.db.database import get_db
from app.modules.auth.repository import UserRepository
from app.modules.auth.service import UserService
from app.modules.followup.repository import FollowUpRepository
from app.modules.followup.service import FollowUpService
from app.modules.hcp.repository import HCPRepository
from app.modules.hcp.service import HCPService
from app.modules.interaction.repository import InteractionRepository
from app.modules.interaction.service import InteractionService

def get_hcp_service(db: AsyncSession = Depends(get_db)):
    hcp_repository = HCPRepository(db)
    user_repository = UserRepository(db)

    return HCPService(
        repository=hcp_repository,
        user_repository=user_repository,
    )


def get_interaction_service(db: AsyncSession = Depends(get_db)):
    repository = InteractionRepository(db)
    return InteractionService(repository, HCPRepository(db))


def get_user_service(db: AsyncSession = Depends(get_db)):
    repository = UserRepository(db)
    return UserService(repository)


def get_followup_service(db: AsyncSession = Depends(get_db)):
    repository = FollowUpRepository(db)
    return FollowUpService(repository, InteractionRepository(db), UserRepository(db))


def require_roles(*allowed_roles: str):
    async def role_checker(
        current_user=Depends(get_current_user),
    ):
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action.",
            )

        return current_user

    return role_checker


def require_permission(permission: Permission):
    async def permission_checker(
        current_user=Depends(get_current_user),
    ):
        if not has_permission(current_user.role, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action.",
            )

        return current_user

    return permission_checker
from pydantic import BaseModel
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from app.core.authorization import Permission
from app.core.dependencies import get_current_user, get_user_service, require_permission
from app.modules.auth.schemas import PaginatedUserResponse, UserPhoneUpdate, UserResponse, UserRoleUpdate, UserSearch, UserSessionResponse
from app.modules.auth.service import UserService
from sqlalchemy import text, update
from datetime import datetime, timezone
from app.modules.auth.models import UserSession

router = APIRouter()


@router.delete("/users/{id}", status_code=204)
async def delete_user(id: int, service=Depends(get_user_service),
                      user=Depends(require_permission(Permission.USERS_MANAGE))):
    repo = service.repository
    await repo.lock_role_changes()
    actor = await repo.get_by_id(user.id, fresh=True)
    if actor is None or not actor.is_active or actor.role != "admin" or id == actor.id:
        raise HTTPException(403, "You cannot delete this account")
    target = await repo.get_by_id(id, for_update=True)
    if target is None:
        raise HTTPException(404, "User not found")
    if target.is_active:
        raise HTTPException(409, "Deactivate the account before deleting it")
    linked = await repo.db.scalar(text("""
        SELECT EXISTS(SELECT 1 FROM hcps WHERE assigned_to=:id)
            OR EXISTS(SELECT 1 FROM interactions WHERE user_id=:id)
            OR EXISTS(SELECT 1 FROM followups WHERE assigned_to=:id)
    """), {"id": id})
    if linked:
        raise HTTPException(409, "This account has CRM records. Keep it deactivated to preserve its history.")
    await repo.db.execute(text("""
        INSERT INTO audit_events(actor_id, resource, record_id, action, source, changes)
        VALUES (:actor, 'users', :id, 'DELETE', 'api', jsonb_build_object('role',
                jsonb_build_object('old', CAST(:role AS text), 'new', NULL)))
    """), {"actor": actor.id, "id": id, "role": target.role})
    await repo.db.delete(target)
    await repo.db.commit()


@router.post("/users/{id}/deactivate", status_code=204)
async def deactivate_user(id: int, service=Depends(get_user_service),
                          user=Depends(require_permission(Permission.USERS_MANAGE))):
    await set_user_active(id, False, service, user.id)


@router.post("/users/{id}/activate", status_code=204)
async def activate_user(id: int, service=Depends(get_user_service),
                        user=Depends(require_permission(Permission.USERS_MANAGE))):
    await set_user_active(id, True, service, user.id)


async def set_user_active(user_id: int, active: bool, service: UserService, actor_id: int):
    repo = service.repository
    await repo.lock_role_changes()
    actor = await repo.get_by_id(actor_id, fresh=True)
    if actor is None or not actor.is_active or actor.role != "admin" or user_id == actor_id:
        raise HTTPException(403, "You cannot change this account's active status")
    target = await repo.get_by_id(user_id, for_update=True)
    if target is None:
        raise HTTPException(404, "User not found")
    if target.is_active == active:
        return
    target.is_active = active
    target.token_version += 1
    if not active:
        await repo.db.execute(update(UserSession).where(
            UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
        ).values(revoked_at=datetime.now(timezone.utc)))
    await repo.db.commit()


@router.get("/users/me/sessions", response_model=list[UserSessionResponse])
async def list_sessions(request: Request, current_user=Depends(get_current_user),
                        service=Depends(get_user_service)):
    return await service.repository.active_devices(current_user.id, request.state.session_family_id)


@router.delete("/users/me/sessions/{session_id}", status_code=204)
async def revoke_device(session_id: int, current_user=Depends(get_current_user),
                        service=Depends(get_user_service)):
    family = await service.repository.device_family(current_user.id, session_id)
    if family is None:
        raise HTTPException(404, "Session not found")
    await service.repository.revoke_session_family(current_user.id, family)


class DirectoryMember(BaseModel):
    id: int
    name: str
    role: str
    is_active: bool


class DirectoryPage(BaseModel):
    items: list[DirectoryMember]
    page: int
    limit: int
    total: int
    pages: int


@router.get("/users", response_model=PaginatedUserResponse | DirectoryPage)
async def get_users(
    page:int = Query(1,ge=1),
    limit:int = Query(20,ge=1,le=50),
    filters: UserSearch = Depends(),
    service: UserService = Depends(get_user_service),
    current_user=Depends(require_permission(Permission.USERS_READ)),
):
    if current_user.role == "compliance_officer":
        if filters.model_dump(exclude_none=True):
            raise HTTPException(403, "Only administrators can search users")
        result = await service.get_all_users(page, limit)
        result["items"] = [
            {"id": member.id, "name": member.name, "role": member.role, "is_active": member.is_active}
            for member in result["items"]
        ]
        return result
    if not filters.model_dump(exclude_none=True):
        return await service.get_all_users(page, limit)
    if current_user.role != "admin":
        raise HTTPException(403, "Only administrators can search users")
    return await service.get_all_users(page, limit, filters)


@router.get("/users/me", response_model=UserResponse)
async def get_my_profile(current_user=Depends(get_current_user)):
    return current_user


@router.patch("/users/me", response_model=UserResponse)
async def update_my_phone(data: UserPhoneUpdate, current_user=Depends(get_current_user),
                          service=Depends(get_user_service)):
    return await service.repository.update_user(current_user, {"phone": data.phone})


@router.get("/users/{id}", response_model=UserResponse | DirectoryMember)
async def get_user(
    id: int,
    service: UserService = Depends(get_user_service),
    current_user=Depends(require_permission(Permission.USERS_READ)),
):
    user = await service.get_user_by_id(id)

    if user is None:
        raise HTTPException(status_code=404, detail="User Not Found")

    if current_user.role == "compliance_officer":
        return DirectoryMember.model_validate(user, from_attributes=True)
    return user

@router.patch("/users/{id}/role", response_model=UserResponse)
async def update_user_role(
    id: int,
    role_data: UserRoleUpdate,
    service: UserService = Depends(get_user_service),
    current_user=Depends(require_permission(Permission.USERS_MANAGE)),
):
    if id == current_user.id:
        raise HTTPException(
            status_code=403,
            detail="You cannot change your own role.",
        )

    try:
        user = await service.update_user_role(id, role_data.role, actor_id=current_user.id)

    except (ValueError, PermissionError) as error:
        raise HTTPException(
            status_code=403,
            detail=str(error),
        )

    if user is None:
        raise HTTPException(
            status_code=404,
            detail="User Not Found",
        )

    return user

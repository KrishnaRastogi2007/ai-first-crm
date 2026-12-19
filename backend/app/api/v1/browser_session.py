"""Same-origin browser sessions backed by the existing rotating refresh token."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from fastapi.security import OAuth2PasswordRequestForm

from app.api.middleware.rate_limit import limit_login_attempts
from app.api.v1.auth import login_user
from app.core.config import settings
from app.core.dependencies import get_user_service
from app.modules.auth.service import UserService

COOKIE_NAME = "svr_crm_refresh"
COOKIE_PATH = "/api/v1/auth/browser"
TAB_COOKIE_NAME = "svr_crm_tab_refresh"


async def validate_browser_request(request: Request):
    # Same-origin POSTs carry this header; cross-site forms cannot set it.
    if request.headers.get("x-crm-session") != "1":
        raise HTTPException(403, "Invalid browser session request")
    origin = request.headers.get("origin")
    if settings.APP_ENV == "production":
        allowed = {*settings.CORS_ALLOWED_ORIGINS, settings.API_BASE_URL.rstrip("/")}
        if origin not in allowed:
            raise HTTPException(403, "Invalid browser session origin")


router = APIRouter(
    prefix="/auth/browser", dependencies=[Depends(validate_browser_request)]
)


def cookie_scope(request: Request):
    browser_id = request.path_params.get("browser_id")
    if browser_id is None:
        return COOKIE_NAME, COOKIE_PATH
    try:
        if str(UUID(browser_id)) != browser_id:
            raise ValueError
    except (ValueError, TypeError):
        raise HTTPException(422, "Invalid browser session identifier") from None
    return TAB_COOKIE_NAME, f"{COOKIE_PATH}/{browser_id}/"


def issue_browser_session(tokens, scope):
    name, path = scope
    response = JSONResponse(
        {"access_token": tokens["access_token"], "token_type": "bearer"},
        headers={"Cache-Control": "no-store"},
    )
    response.set_cookie(
        name,
        tokens["refresh_token"],
        max_age=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path=path,
        secure=settings.APP_ENV == "production",
        httponly=True,
        samesite="strict",
    )
    return response


def clear_browser_session(response, scope):
    name, path = scope
    response.delete_cookie(
        name,
        path=path,
        secure=settings.APP_ENV == "production",
        httponly=True,
        samesite="strict",
    )
    return response


@router.post("/login", dependencies=[Depends(limit_login_attempts)])
@router.post("/{browser_id}/login", dependencies=[Depends(limit_login_attempts)])
async def browser_login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    service: UserService = Depends(get_user_service),
):
    scope = cookie_scope(request)
    tokens = await login_user(request, form_data, service)
    previous = request.cookies.get(scope[0])
    if previous:
        await service.logout_user_session(previous)
    return issue_browser_session(tokens, scope)


@router.post("/refresh")
@router.post("/{browser_id}/refresh")
async def browser_refresh(
    request: Request, service: UserService = Depends(get_user_service)
):
    scope = cookie_scope(request)
    token = request.cookies.get(scope[0])
    tokens = await service.refresh_user_session(token) if token else None
    if not tokens:
        return clear_browser_session(
            JSONResponse(
                {"error": {"message": "Session expired. Sign in again."}},
                status_code=401,
                headers={"Cache-Control": "no-store"},
            ),
            scope,
        )
    return issue_browser_session(tokens, scope)


@router.post("/logout", status_code=204)
@router.post("/{browser_id}/logout", status_code=204)
async def browser_logout(
    request: Request, service: UserService = Depends(get_user_service)
):
    scope = cookie_scope(request)
    token = request.cookies.get(scope[0])
    if token:
        await service.logout_user_session(token)
    return clear_browser_session(
        Response(status_code=204, headers={"Cache-Control": "no-store"}), scope
    )

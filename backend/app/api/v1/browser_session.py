"""Same-origin browser sessions backed by the existing rotating refresh token."""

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


def issue_browser_session(tokens):
    response = JSONResponse(
        {"access_token": tokens["access_token"], "token_type": "bearer"},
        headers={"Cache-Control": "no-store"},
    )
    response.set_cookie(
        COOKIE_NAME,
        tokens["refresh_token"],
        max_age=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path=COOKIE_PATH,
        secure=settings.APP_ENV == "production",
        httponly=True,
        samesite="strict",
    )
    return response


def clear_browser_session(response):
    response.delete_cookie(
        COOKIE_NAME,
        path=COOKIE_PATH,
        secure=settings.APP_ENV == "production",
        httponly=True,
        samesite="strict",
    )
    return response


@router.post("/login", dependencies=[Depends(limit_login_attempts)])
async def browser_login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    service: UserService = Depends(get_user_service),
):
    tokens = await login_user(request, form_data, service)
    previous = request.cookies.get(COOKIE_NAME)
    if previous:
        await service.logout_user_session(previous)
    return issue_browser_session(tokens)


@router.post("/refresh")
async def browser_refresh(
    request: Request, service: UserService = Depends(get_user_service)
):
    token = request.cookies.get(COOKIE_NAME)
    tokens = await service.refresh_user_session(token) if token else None
    if not tokens:
        return clear_browser_session(
            JSONResponse(
                {"error": {"message": "Session expired. Sign in again."}},
                status_code=401,
                headers={"Cache-Control": "no-store"},
            )
        )
    return issue_browser_session(tokens)


@router.post("/logout", status_code=204)
async def browser_logout(
    request: Request, service: UserService = Depends(get_user_service)
):
    token = request.cookies.get(COOKIE_NAME)
    if token:
        await service.logout_user_session(token)
    return clear_browser_session(
        Response(status_code=204, headers={"Cache-Control": "no-store"})
    )

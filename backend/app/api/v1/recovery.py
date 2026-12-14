
from fastapi import APIRouter, Depends, HTTPException, Request

from app.api.middleware.rate_limit import shared_limit
from app.core.config import settings
from app.core.dependencies import get_user_service
from app.integrations.mail import mail_is_configured
from app.modules.auth.schemas import ForgotPassword, ResetPassword, ResetToken

router = APIRouter(prefix="/auth")


@router.post("/forgot-password", status_code=202)
async def forgot_password(data: ForgotPassword, request: Request,
                          service=Depends(get_user_service)):
    if not mail_is_configured() or not settings.PASSWORD_RESET_URL.startswith("https://"):
        raise HTTPException(503, "Password recovery is unavailable")
    if settings.APP_ENV == "production":
        await shared_limit(request, "recovery", 5)
    await service.queue_password_reset(data.email)
    return {"message": "If the account is eligible, a reset email will be sent."}


@router.post("/reset-password/check")
async def check_reset_password(data: ResetToken, request: Request, service=Depends(get_user_service)):
    if settings.APP_ENV == "production":
        await shared_limit(request, "password-reset-check", 20)
    expires_in = await service.reset_token_lifetime(data.token)
    if expires_in is None:
        raise HTTPException(400, "Reset link is invalid or expired")
    return {"expires_in_seconds": expires_in}


@router.post("/reset-password")
async def reset_password(data: ResetPassword, request: Request, service=Depends(get_user_service)):
    if settings.APP_ENV == "production":
        await shared_limit(request, "password-reset", 5)
    if await service.reset_password(data.token, data.new_password):
        return {"message": "Password reset successfully"}
    raise HTTPException(400, "Reset link is invalid or expired")

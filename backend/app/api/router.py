from fastapi import APIRouter
from app.api.v1.analytics import router as analytics_router
from app.api.v1.data_transfer import router as data_transfer_router
from app.api.v1.compliance import router as compliance_router
from app.api.v1.products import router as products_router
from app.api.v1.mail import router as mail_router
from app.audit.router import router as audit_router
from app.api.v1.recovery import router as recovery_router
from app.api.v1.audio import router as audio_router

from app.api.v1.auth import router as auth_router
from app.api.v1.browser_session import router as browser_session_router
from app.api.v1.followups import router as followup_router
from app.api.v1.hcps import router as hcp_router
from app.api.v1.interactions import router as interaction_router
from app.api.v1.users import router as users_router
from app.api.v1.chat import router as chat_router

from app.api.v1.system import router as system_router

from app.api.v1.visit_maps import router as visit_maps_router

api_router = APIRouter()
api_router.include_router(visit_maps_router)
api_router.include_router(system_router)
api_router.include_router(analytics_router)
api_router.include_router(data_transfer_router)
api_router.include_router(mail_router)
api_router.include_router(compliance_router)
api_router.include_router(products_router)
api_router.include_router(audit_router)
api_router.include_router(recovery_router)
api_router.include_router(audio_router)


api_router.include_router(auth_router)
api_router.include_router(browser_session_router)
api_router.include_router(hcp_router)
api_router.include_router(interaction_router)
api_router.include_router(followup_router)
api_router.include_router(users_router)
api_router.include_router(chat_router)

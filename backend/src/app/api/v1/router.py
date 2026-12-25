from fastapi import APIRouter

from app.api.v1.admin import router as admin_router
from app.api.v1.auth import router as auth_router
from app.api.v1.comment import router as comment_router
from app.api.v1.label import router as label_router
from app.api.v1.moderation import (
    appeal_moderation_router,
    comment_moderation_router,
    report_moderation_router,
    user_moderation_router,
)
from app.api.v1.moderation import router as moderation_router
from app.api.v1.notification import router as notification_router
from app.api.v1.user import router as user_router
from app.api.v1.video import router as video_router

api_router = APIRouter()

api_router.include_router(auth_router)
api_router.include_router(admin_router)
api_router.include_router(comment_router)
api_router.include_router(label_router)
api_router.include_router(moderation_router)
api_router.include_router(comment_moderation_router)
api_router.include_router(report_moderation_router)
api_router.include_router(appeal_moderation_router)
api_router.include_router(user_moderation_router)
api_router.include_router(notification_router)
api_router.include_router(user_router)
api_router.include_router(video_router)

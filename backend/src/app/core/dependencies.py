from collections.abc import AsyncGenerator
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db_session import AsyncSessionLocal
from app.core.enums import UserRole
from app.core.exceptions import InvalidTokenException, PermissionDeniedException
from app.core.security import decode_token
from app.models.access_token_blacklist import AccessTokenBlacklist
from app.models.user import User
from app.repositories.access_token_blacklist import AccessTokenBlacklistRepository
from app.repositories.refresh_token_family import RefreshTokenFamilyRepository
from app.repositories.user import UserRepository
from app.services.admin_services import AdminService
from app.services.auth_services import AuthService
from app.services.email_services import EmailService
from app.services.label_services import LabelService
from app.services.moderation_services import ModerationService
from app.services.notification_services import NotificationService
from app.services.redis_services import RedisService
from app.services.storage_services import StorageService
from app.services.user_services import UserService
from app.services.video_feed_services import VideoFeedService
from app.services.video_services import VideoService


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


def get_email_service() -> EmailService:
    return EmailService()


def get_auth_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthService:
    return AuthService(db)


def get_storage_service() -> StorageService:
    return StorageService()


def get_redis_service(request: Request) -> RedisService:
    return RedisService(request.app.state.redis_client)


def get_user_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
    redis_service: Annotated[RedisService, Depends(get_redis_service)],
) -> UserService:
    return UserService(db, storage_service, redis_service)


def get_admin_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
    redis_service: Annotated[RedisService, Depends(get_redis_service)],
) -> AdminService:
    return AdminService(db, storage_service, redis_service)


def get_label_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    redis_service: Annotated[RedisService, Depends(get_redis_service)],
) -> LabelService:
    return LabelService(db, redis_service)


def get_video_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
    redis_service: Annotated[RedisService, Depends(get_redis_service)],
) -> VideoService:
    return VideoService(db, storage_service, redis_service)


def get_moderation_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
    redis_service: Annotated[RedisService, Depends(get_redis_service)],
) -> ModerationService:
    return ModerationService(db, storage_service, redis_service)


def get_notification_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
    redis_service: Annotated[RedisService, Depends(get_redis_service)],
) -> NotificationService:
    return NotificationService(db, storage_service, redis_service)


def get_video_feed_service(
    db: Annotated[AsyncSession, Depends(get_db)],
    storage_service: Annotated[StorageService, Depends(get_storage_service)],
    redis_service: Annotated[RedisService, Depends(get_redis_service)],
) -> VideoFeedService:
    return VideoFeedService(db, storage_service, redis_service)


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")
optional_oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/v1/auth/login",
    auto_error=False,
)


async def get_current_token(token: Annotated[str, Depends(oauth2_scheme)]) -> str:
    return token


async def _get_active_user(token: str, db: AsyncSession) -> User:
    try:
        payload = decode_token(token)
        if payload.get("type") != "access":
            raise InvalidTokenException()
        user_id = UUID(payload["sub"])
        family_id = UUID(payload["fid"])
        jti = str(payload["jti"])
        token_version = int(payload["token_version"])
    except (jwt.InvalidTokenError, KeyError, ValueError, TypeError, OverflowError):
        raise InvalidTokenException() from None

    blacklist_repo = AccessTokenBlacklistRepository(db)
    if await blacklist_repo.exists([AccessTokenBlacklist.jti == jti]):
        raise InvalidTokenException()
    user_repo = UserRepository(db)
    user = await user_repo.get_by_id(user_id)
    if (
        user is None
        or not user.is_active
        or user.deleted_at is not None
        or not user.is_email_verified
        or user.token_version != token_version
    ):
        raise InvalidTokenException()
    family_repo = RefreshTokenFamilyRepository(db)
    family = await family_repo.get_by_id(family_id)
    if family is None or family.user_id != user_id or family.status is not None:
        raise InvalidTokenException()
    return user


async def get_current_active_user(
    token: Annotated[str, Depends(get_current_token)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    return await _get_active_user(token, db)


async def get_current_admin(
    current_user: Annotated[User, Depends(get_current_active_user)],
) -> User:
    if current_user.role not in {UserRole.ADMIN, UserRole.SUPER_ADMIN}:
        raise PermissionDeniedException()
    return current_user


async def get_current_moderator(
    current_user: Annotated[User, Depends(get_current_active_user)],
) -> User:
    if current_user.role != UserRole.MODERATOR:
        raise PermissionDeniedException()
    return current_user


async def get_current_moderator_or_admin(
    current_user: Annotated[User, Depends(get_current_active_user)],
) -> User:
    if current_user.role not in {
        UserRole.ADMIN,
        UserRole.SUPER_ADMIN,
        UserRole.MODERATOR,
    }:
        raise PermissionDeniedException()
    return current_user


async def get_optional_current_active_user(
    token: Annotated[str | None, Depends(optional_oauth2_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User | None:
    if token is None:
        return None
    return await _get_active_user(token, db)

from collections.abc import AsyncGenerator
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db_session import AsyncSessionLocal
from app.core.exceptions import InvalidTokenException
from app.core.security import decode_token
from app.models.access_token_blacklist import AccessTokenBlacklist
from app.models.user import User
from app.repositories.access_token_blacklist import AccessTokenBlacklistRepository
from app.repositories.refresh_token_family import RefreshTokenFamilyRepository
from app.repositories.user import UserRepository
from app.services.auth_services import AuthService


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


def get_auth_service(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthService:
    return AuthService(db)


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


async def get_current_token(
    token: Annotated[str, Depends(oauth2_scheme)],
) -> str:
    return token


async def get_current_active_user(
    token: Annotated[str, Depends(get_current_token)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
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

    # 1. Kiểm tra Access Token đã bị đưa vào blacklist chưa
    blacklist_repo = AccessTokenBlacklistRepository(db)
    if await blacklist_repo.exists([AccessTokenBlacklist.jti == jti]):
        raise InvalidTokenException()

    # 2. Kiểm tra User còn tồn tại, active và khớp token_version
    user_repo = UserRepository(db)
    user = await user_repo.get_by_id(user_id)
    if (
        user is None
        or not user.is_active
        or user.deleted_at is not None
        or user.token_version != token_version
    ):
        raise InvalidTokenException()

    # 3. Kiểm tra Family chưa bị revoke / compromised
    family_repo = RefreshTokenFamilyRepository(db)
    family = await family_repo.get_by_id(family_id)
    if family is None or family.user_id != user_id or family.status is not None:
        raise InvalidTokenException()

    return user

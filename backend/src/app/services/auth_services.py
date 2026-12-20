from datetime import datetime, timezone
from uuid import UUID

import jwt
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import DEFAULT_TOKEN_VERSION
from app.core.enums import RefreshTokenFamilyStatus, UserRole
from app.core.exceptions import (
    EmailAlreadyExistsException,
    InvalidCredentialsException,
    InvalidTokenException,
    OldPasswordIncorrectException,
    UsernameAlreadyExistsException,
)
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.user import User
from app.repositories.access_token_blacklist import (
    AccessTokenBlacklistRepository,
)
from app.repositories.refresh_token import RefreshTokenRepository
from app.repositories.refresh_token_family import RefreshTokenFamilyRepository
from app.repositories.user import UserRepository
from app.schemas.auth import RegisterRequest, TokenResponse


class AuthService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.user_repo = UserRepository(db)
        self.blacklist_repo = AccessTokenBlacklistRepository(db)
        self.refresh_token_repo = RefreshTokenRepository(db)
        self.family_repo = RefreshTokenFamilyRepository(db)

    # -------------------------
    # 1. Register
    # -------------------------

    async def register(self, payload: RegisterRequest) -> User:
        email = payload.email
        username = payload.username

        if await self.user_repo.exists([User.email == email]):
            raise EmailAlreadyExistsException()

        if await self.user_repo.exists([User.username == username]):
            raise UsernameAlreadyExistsException()

        user_data = {
            "email": email,
            "username": username,
            "display_name": payload.display_name,
            "password_hash": hash_password(payload.password),
            "role": UserRole.USER,
            "is_active": True,
            "token_version": DEFAULT_TOKEN_VERSION,
        }

        try:
            user = await self.user_repo.create(user_data)
            await self.db.commit()
            await self.db.refresh(user)
            return user
        except IntegrityError:
            await self.db.rollback()
            if await self.user_repo.exists([User.email == email]):
                raise EmailAlreadyExistsException() from None
            raise UsernameAlreadyExistsException() from None

    # -------------------------
    # 2. Login
    # -------------------------

    async def login(self, username: str, password: str) -> TokenResponse:
        user = await self.user_repo.get_by_identifier(username.strip().lower())

        if (
            user is None
            or not user.is_active
            or user.deleted_at is not None
            or user.password_hash is None
            or not verify_password(password, user.password_hash)
        ):
            raise InvalidCredentialsException()

        family = await self.family_repo.create({"user_id": user.id})

        access_token, _, _ = create_access_token(
            user_id=user.id,
            family_id=family.id,
            token_version=user.token_version,
        )
        refresh_token, _, refresh_expires_at = create_refresh_token(
            user_id=user.id,
            family_id=family.id,
            token_version=user.token_version,
        )

        await self.refresh_token_repo.create(
            {
                "family_id": family.id,
                "token_hash": hash_token(refresh_token),
                "expires_at": refresh_expires_at,
            }
        )

        await self.db.commit()

        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
        )

    # -------------------------
    # 3. Logout
    # -------------------------

    async def logout(self, user_id: UUID, access_token: str) -> None:
        try:
            payload = decode_token(access_token)
            fid = UUID(payload["fid"])
            jti = str(payload["jti"])
            exp = int(payload["exp"])
        except (jwt.InvalidTokenError, KeyError, ValueError, TypeError, OverflowError):
            raise InvalidTokenException() from None

        family = await self.family_repo.get_by_id_for_update(fid)
        if family is None or family.user_id != user_id or family.status is not None:
            raise InvalidTokenException()

        now = datetime.now(timezone.utc)

        await self.blacklist_repo.create(
            {
                "jti": jti,
                "user_id": user_id,
                "expires_at": datetime.fromtimestamp(exp, tz=timezone.utc),
            }
        )

        family.status = RefreshTokenFamilyStatus.REVOKED
        family.revoked_at = now

        await self.db.commit()

    # -------------------------
    # 4. Refresh Token
    # -------------------------

    async def refresh_token(self, refresh_token: str) -> TokenResponse:
        try:
            payload = decode_token(refresh_token)
            if payload.get("type") != "refresh":
                raise InvalidTokenException()

            sub = UUID(payload["sub"])
            fid = UUID(payload["fid"])
            token_version = int(payload["token_version"])
        except (jwt.InvalidTokenError, KeyError, ValueError, TypeError, OverflowError):
            raise InvalidTokenException() from None

        token_record = await self.refresh_token_repo.get_by_hash_for_update(
            hash_token(refresh_token)
        )
        if token_record is None or token_record.family_id != fid:
            raise InvalidTokenException()

        family = await self.family_repo.get_by_id_for_update(token_record.family_id)
        if family is None or family.user_id != sub:
            raise InvalidTokenException()

        now = datetime.now(timezone.utc)

        # Phát hiện reuse attack (Refresh Token cũ bị dùng lại)
        if token_record.revoked_at is not None:
            if family.status is None:
                family.status = RefreshTokenFamilyStatus.COMPROMISED
                family.revoked_at = now
                await self.db.commit()
            raise InvalidTokenException()

        expires_at = token_record.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)

        if family.status is not None or expires_at <= now:
            raise InvalidTokenException()

        user = await self.user_repo.get_by_id(sub)
        if (
            user is None
            or not user.is_active
            or user.deleted_at is not None
            or user.token_version != token_version
        ):
            raise InvalidTokenException()

        token_record.revoked_at = now

        new_access_token, _, _ = create_access_token(
            user_id=user.id,
            family_id=family.id,
            token_version=user.token_version,
        )
        new_refresh_token, _, new_refresh_expires_at = create_refresh_token(
            user_id=user.id,
            family_id=family.id,
            token_version=user.token_version,
        )

        await self.refresh_token_repo.create(
            {
                "family_id": family.id,
                "token_hash": hash_token(new_refresh_token),
                "expires_at": new_refresh_expires_at,
            }
        )

        await self.db.commit()

        return TokenResponse(
            access_token=new_access_token,
            refresh_token=new_refresh_token,
            token_type="bearer",
        )

    # -------------------------
    # 5. Change Password
    # -------------------------

    async def change_password(
        self,
        user: User,
        old_password: str,
        new_password: str,
    ) -> None:
        if user.password_hash is None or not verify_password(
            old_password, user.password_hash
        ):
            raise OldPasswordIncorrectException()

        now = datetime.now(timezone.utc)
        user.password_hash = hash_password(new_password)
        user.token_version += 1

        await self.family_repo.revoke_all_by_user(
            user_id=user.id,
            revoked_at=now,
        )

        await self.db.commit()

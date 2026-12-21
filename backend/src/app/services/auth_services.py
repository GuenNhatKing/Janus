from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    DEFAULT_TOKEN_VERSION,
    EMAIL_OTP_EXPIRE_MINUTES,
    EMAIL_OTP_MAX_ATTEMPTS,
    EMAIL_OTP_RESEND_COOLDOWN_SECONDS,
    EMAIL_VERIFICATION_OTP_TASK,
)
from app.core.enums import OutboxEventStatus, RefreshTokenFamilyStatus, UserRole
from app.core.exceptions import (
    EmailNotVerifiedException,
    EmailVerificationOTPAttemptsExceededException,
    EmailVerificationOTPCooldownException,
    EmailAlreadyExistsException,
    InvalidCredentialsException,
    InvalidEmailVerificationOTPException,
    InvalidTokenException,
    OldPasswordIncorrectException,
    UsernameAlreadyExistsException,
)
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_email_otp,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.email_verification_otp import EmailVerificationOTP
from app.models.user import User
from app.repositories.access_token_blacklist import AccessTokenBlacklistRepository
from app.repositories.email_verification_otp import EmailVerificationOTPRepository
from app.repositories.outbox_event import OutboxEventRepository
from app.repositories.refresh_token import RefreshTokenRepository
from app.repositories.refresh_token_family import RefreshTokenFamilyRepository
from app.repositories.user import UserRepository
from app.schemas.auth import RegisterRequest, TokenResponse
from app.utils.otp import generate_otp


class AuthService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.user_repo = UserRepository(db)
        self.blacklist_repo = AccessTokenBlacklistRepository(db)
        self.refresh_token_repo = RefreshTokenRepository(db)
        self.family_repo = RefreshTokenFamilyRepository(db)
        self.otp_repo = EmailVerificationOTPRepository(db)
        self.outbox_repo = OutboxEventRepository(db)

    async def register(self, payload: RegisterRequest) -> User:
        email = payload.email
        username = payload.username
        if await self.user_repo.exists([User.email == email]):
            raise EmailAlreadyExistsException()
        if await self.user_repo.exists([User.username == username]):
            raise UsernameAlreadyExistsException()

        try:
            user = await self.user_repo.create({
                "email": email,
                "username": username,
                "display_name": payload.display_name,
                "password_hash": hash_password(payload.password),
                "role": UserRole.USER,
                "is_active": True,
                "is_email_verified": False,
                "token_version": DEFAULT_TOKEN_VERSION,
            })
            await self.db.commit()
            await self.db.refresh(user)
        except IntegrityError:
            await self.db.rollback()
            if await self.user_repo.exists([User.email == email]):
                raise EmailAlreadyExistsException() from None
            raise UsernameAlreadyExistsException() from None

        await self._issue_email_verification_otp(user)
        await self.db.refresh(user)
        return user

    async def request_email_verification(self, email: str) -> None:
        user = await self.user_repo.get_by_email_for_update(email)
        if user is None or user.is_email_verified or not user.is_active:
            raise InvalidEmailVerificationOTPException()
        await self._issue_email_verification_otp(user)

    async def _issue_email_verification_otp(self, user: User) -> None:
        user_id = user.id
        recipient = user.email
        now = datetime.now(timezone.utc)
        otp_record = await self.otp_repo.get_by_user_id_for_update(user_id)
        if otp_record is not None:
            sent_at = otp_record.sent_at
            if sent_at.tzinfo is None:
                sent_at = sent_at.replace(tzinfo=timezone.utc)
            elapsed = int((now - sent_at).total_seconds())
            if elapsed < EMAIL_OTP_RESEND_COOLDOWN_SECONDS:
                raise EmailVerificationOTPCooldownException(
                    EMAIL_OTP_RESEND_COOLDOWN_SECONDS - elapsed
                )

        otp = generate_otp()
        expires_at = now + timedelta(minutes=EMAIL_OTP_EXPIRE_MINUTES)
        values = {
            "code_hash": hash_email_otp(otp),
            "expires_at": expires_at,
            "sent_at": now,
            "failed_attempts": 0,
        }
        if otp_record is None:
            await self.otp_repo.create({"user_id": user_id, **values})
        else:
            await self.otp_repo.update(otp_record, values)

        await self.outbox_repo.create({
            "task_name": EMAIL_VERIFICATION_OTP_TASK,
            "payload": {
                "user_id": str(user_id),
                "recipient": recipient,
                "otp": otp,
                "expires_at": expires_at.isoformat(),
            },
            "status": OutboxEventStatus.PENDING,
        })
        await self.db.commit()

    async def confirm_email_verification(self, email: str, otp: str) -> None:
        user = await self.user_repo.get_by_email_for_update(email)
        if user is None or user.is_email_verified:
            raise InvalidEmailVerificationOTPException()
        otp_record = await self.otp_repo.get_by_user_id_for_update(user.id)
        if otp_record is None:
            raise InvalidEmailVerificationOTPException()

        now = datetime.now(timezone.utc)
        expires_at = otp_record.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= now:
            await self.otp_repo.delete(otp_record)
            await self.db.commit()
            raise InvalidEmailVerificationOTPException()
        if otp_record.failed_attempts >= EMAIL_OTP_MAX_ATTEMPTS:
            raise EmailVerificationOTPAttemptsExceededException()

        if not __import__("hmac").compare_digest(
            otp_record.code_hash, hash_email_otp(otp)
        ):
            otp_record.failed_attempts += 1
            await self.db.commit()
            if otp_record.failed_attempts >= EMAIL_OTP_MAX_ATTEMPTS:
                raise EmailVerificationOTPAttemptsExceededException()
            raise InvalidEmailVerificationOTPException()

        user.is_email_verified = True
        await self.otp_repo.delete(otp_record)
        await self.db.commit()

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
        if not user.is_email_verified:
            raise EmailNotVerifiedException()

        family = await self.family_repo.create({"user_id": user.id})
        access_token, _, _ = create_access_token(
            user_id=user.id, family_id=family.id, token_version=user.token_version
        )
        refresh_token, _, refresh_expires_at = create_refresh_token(
            user_id=user.id, family_id=family.id, token_version=user.token_version
        )
        await self.refresh_token_repo.create({
            "family_id": family.id,
            "token_hash": hash_token(refresh_token),
            "expires_at": refresh_expires_at,
        })
        await self.db.commit()
        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
        )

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
        await self.blacklist_repo.create({
            "jti": jti,
            "user_id": user_id,
            "expires_at": datetime.fromtimestamp(exp, tz=timezone.utc),
        })
        family.status = RefreshTokenFamilyStatus.REVOKED
        family.revoked_at = now
        await self.db.commit()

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
            or not user.is_email_verified
            or user.token_version != token_version
        ):
            raise InvalidTokenException()
        token_record.revoked_at = now
        new_access_token, _, _ = create_access_token(
            user_id=user.id, family_id=family.id, token_version=user.token_version
        )
        new_refresh_token, _, new_refresh_expires_at = create_refresh_token(
            user_id=user.id, family_id=family.id, token_version=user.token_version
        )
        await self.refresh_token_repo.create({
            "family_id": family.id,
            "token_hash": hash_token(new_refresh_token),
            "expires_at": new_refresh_expires_at,
        })
        await self.db.commit()
        return TokenResponse(
            access_token=new_access_token,
            refresh_token=new_refresh_token,
            token_type="bearer",
        )

    async def change_password(
        self, user: User, old_password: str, new_password: str
    ) -> None:
        if user.password_hash is None or not verify_password(
            old_password, user.password_hash
        ):
            raise OldPasswordIncorrectException()
        now = datetime.now(timezone.utc)
        user.password_hash = hash_password(new_password)
        user.token_version += 1
        await self.family_repo.revoke_all_by_user(user.id, now)
        await self.db.commit()

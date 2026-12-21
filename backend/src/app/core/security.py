import hashlib
import hmac
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import jwt
from pwdlib import PasswordHash

from app.core.config import settings

password_hasher = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return password_hasher.verify(password, password_hash)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hash_email_otp(otp: str) -> str:
    return hmac.new(
        settings.secret_key.encode("utf-8"),
        otp.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def create_token(
    user_id: UUID,
    family_id: UUID,
    token_version: int,
    token_type: str,
    expires_delta: timedelta,
) -> tuple[str, str, datetime]:
    now = datetime.now(timezone.utc)
    expires_at = now + expires_delta
    jti = uuid4().hex
    payload = {
        "sub": str(user_id),
        "fid": str(family_id),
        "jti": jti,
        "type": token_type,
        "token_version": token_version,
        "iat": now,
        "exp": expires_at,
    }
    encoded = jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)
    return encoded, jti, expires_at


def create_playback_token(
    video_id: UUID,
    user_id: UUID | None,
    expires_delta: timedelta,
) -> tuple[str, datetime]:
    now = datetime.now(timezone.utc)
    expires_at = now + expires_delta
    payload = {
        "type": "playback",
        "video_id": str(video_id),
        "iat": now,
        "exp": expires_at,
    }
    if user_id is not None:
        payload["sub"] = str(user_id)
    encoded = jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)
    return encoded, expires_at


def create_access_token(
    user_id: UUID,
    family_id: UUID,
    token_version: int,
) -> tuple[str, str, datetime]:
    return create_token(
        user_id=user_id,
        family_id=family_id,
        token_version=token_version,
        token_type="access",
        expires_delta=timedelta(minutes=settings.access_token_expire_minutes),
    )


def create_refresh_token(
    user_id: UUID,
    family_id: UUID,
    token_version: int,
) -> tuple[str, str, datetime]:
    return create_token(
        user_id=user_id,
        family_id=family_id,
        token_version=token_version,
        token_type="refresh",
        expires_delta=timedelta(days=settings.refresh_token_expire_days),
    )


def decode_token(token: str) -> dict:
    return jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])

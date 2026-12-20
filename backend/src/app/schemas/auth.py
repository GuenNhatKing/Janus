from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, StringConstraints

from app.core.enums import UserRole
from app.core.validator import (
    NonEmptyStr,
    ValidDisplayName,
    ValidEmail,
    ValidPassword,
    ValidUsername,
)


class RegisterRequest(BaseModel):
    email: ValidEmail
    username: ValidUsername
    display_name: ValidDisplayName
    password: ValidPassword


class EmailVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: ValidEmail


class EmailVerificationConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: ValidEmail
    otp: Annotated[str, StringConstraints(pattern=r"^\d{6}$")]


class RefreshTokenRequest(BaseModel):
    refresh_token: NonEmptyStr


class ChangePasswordRequest(BaseModel):
    old_password: NonEmptyStr
    new_password: ValidPassword


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    username: str
    display_name: str
    bio: str | None
    avatar_url: str | None
    role: UserRole
    is_active: bool
    is_email_verified: bool
    created_at: datetime
    updated_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class MessageResponse(BaseModel):
    message: str

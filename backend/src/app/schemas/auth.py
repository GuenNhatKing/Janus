from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr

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

    created_at: datetime
    updated_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class MessageResponse(BaseModel):
    message: str

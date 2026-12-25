from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.validator import ValidDisplayName, ValidUsername


class UserFollowRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_video_id: UUID | None = None


class AvatarUploadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mime_type: Literal["image/jpeg", "image/png", "image/webp"]


class AvatarUploadResponse(BaseModel):
    upload_url: str
    expires_in: int


class AvatarUploadCompleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mime_type: Literal["image/jpeg", "image/png", "image/webp"]


class AvatarDownloadResponse(BaseModel):
    download_url: str
    expires_in: int | None


class UserUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: ValidUsername = Field(default=None, validate_default=False)
    display_name: ValidDisplayName = Field(default=None, validate_default=False)
    bio: str | None = None


class UserPublicResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    display_name: str
    bio: str | None
    avatar_url: str | None
    is_following: bool = False
    created_at: datetime
    updated_at: datetime


class UserListResponse(BaseModel):
    items: list[UserPublicResponse]
    total: int
    page: int
    page_size: int
    total_pages: int

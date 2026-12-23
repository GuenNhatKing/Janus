from datetime import datetime
from decimal import Decimal
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.enums import (
    AIModerationCategory,
    AIModerationStatus,
    JobName,
    JobStatus,
    UserRole,
    VideoStatus,
)


class AdminAssignableRole(str, Enum):
    USER = "USER"
    MODERATOR = "MODERATOR"
    ADMIN = "ADMIN"


class AdminUserUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: AdminAssignableRole = Field(default=None, validate_default=False)
    is_active: bool = Field(default=None, validate_default=False)


class AdminUserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    username: str
    display_name: str
    bio: str | None
    avatar_url: str | None
    role: UserRole
    is_active: bool
    is_email_verified: bool
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None


class AdminUserListResponse(BaseModel):
    items: list[AdminUserResponse]
    total: int
    page: int
    page_size: int
    total_pages: int



class AdminJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    video_id: UUID
    job_name: JobName
    status: JobStatus
    error_message: str | None
    retry_count: int
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class AdminJobListResponse(BaseModel):
    items: list[AdminJobResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class AdminJobVideoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID
    status: VideoStatus
    caption: str | None
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None


class AdminJobAIModerationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    category: AIModerationCategory
    status: AIModerationStatus
    model_version: str
    review_threshold: Decimal
    block_threshold: Decimal
    max_score: Decimal | None
    created_at: datetime


class AdminJobDetailResponse(AdminJobResponse):
    video: AdminJobVideoResponse
    ai_moderation: AdminJobAIModerationResponse | None


class AdminJobRetryResponse(BaseModel):
    message: str
    job_id: UUID
    status: JobStatus
    outbox_event_id: UUID

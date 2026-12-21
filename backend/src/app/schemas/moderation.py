from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.core.enums import ModerationStatus, ReportStatus, VideoViolationType
from app.core.validator import NonEmptyStr
from app.schemas.video import VideoResponse


class ModerationReviewCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ModerationStatus
    reject_reason: NonEmptyStr | None = None


class ModerationUserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    display_name: str
    avatar_url: str | None


class ModerationCommentVideoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID
    caption: str | None


class ModerationCommentReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    reporter_id: UUID | None
    reporter: ModerationUserResponse | None
    violation_type: VideoViolationType
    detail: str | None
    status: ReportStatus
    created_at: datetime


class ModerationCommentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    video_id: UUID
    author_id: UUID
    parent_id: UUID | None
    content: str
    like_count: int
    reply_count: int
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None
    author: ModerationUserResponse
    video: ModerationCommentVideoResponse
    reports: list[ModerationCommentReportResponse]


class ModerationCommentListResponse(BaseModel):
    items: list[ModerationCommentResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ModerationVideoResponse(VideoResponse):
    model_config = ConfigDict(from_attributes=True)

    owner: ModerationUserResponse
    claimed_by: ModerationUserResponse | None
    claimed_at: datetime | None


class ModerationVideoListResponse(BaseModel):
    items: list[ModerationVideoResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ModerationReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    video_id: UUID
    moderator_id: UUID | None
    moderator: ModerationUserResponse | None
    status: ModerationStatus
    reject_reason: str | None
    created_at: datetime


class ModerationReviewListResponse(BaseModel):
    items: list[ModerationReviewResponse]
    total: int
    page: int
    page_size: int
    total_pages: int

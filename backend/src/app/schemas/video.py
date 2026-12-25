from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import VIDEO_CAPTION_MAX_LENGTH
from app.core.enums import (
    AIModerationCategory,
    AIModerationStatus,
    AppealStatus,
    ReportStatus,
    ThumbnailMimeType,
    VideoMimeType,
    VideoStatus,
    VideoViolationType,
    VideoVisibility,
)
from app.core.validator import NonEmptyStr


class VideoCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mime_type: VideoMimeType = VideoMimeType.MP4
    caption: str | None = Field(default=None, max_length=VIDEO_CAPTION_MAX_LENGTH)
    description: str | None = None
    visibility: VideoVisibility = VideoVisibility.PUBLIC
    allow_comments: bool = True


class VideoUpdateRequest(BaseModel):
    caption: str | None = Field(default=None, max_length=VIDEO_CAPTION_MAX_LENGTH)
    description: str | None = None
    visibility: VideoVisibility | None = None
    allow_comments: bool | None = None
    thumbnail_path: str | None = None


class VideoLabelsUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label_ids: list[UUID]


class VideoReportCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    violation_type: VideoViolationType
    detail: NonEmptyStr | None = None


class VideoCommentReportCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    violation_type: VideoViolationType
    detail: NonEmptyStr | None = None


class VideoAppealCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    detail: NonEmptyStr


class VideoCommentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: NonEmptyStr
    parent_id: UUID | None = None


class VideoCommentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: NonEmptyStr


class VideoCommentReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    comment_id: UUID
    violation_type: VideoViolationType
    detail: str | None
    status: ReportStatus
    created_at: datetime


class VideoCommentResponse(BaseModel):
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


class VideoCommentListResponse(BaseModel):
    items: list[VideoCommentResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class VideoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID
    thumbnail_url: str | None = None
    hls_master_path: str | None
    mime_type: str
    size_bytes: int | None
    video_duration_ms: int | None
    width: int | None
    height: int | None
    caption: str | None
    description: str | None
    visibility: VideoVisibility
    allow_comments: bool
    status: VideoStatus
    view_count: int
    like_count: int
    comment_count: int
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime


class VideoListResponse(BaseModel):
    items: list[VideoResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class VideoUploadResponse(BaseModel):
    video_id: UUID
    upload_url: str
    storage_path: str
    expires_in: int


class VideoUploadCompleteResponse(BaseModel):
    message: str
    video_status: VideoStatus


class VideoPlaybackResponse(BaseModel):
    playback_url: str
    expires_in: int


class ThumbnailUploadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mime_type: ThumbnailMimeType = ThumbnailMimeType.JPEG


class ThumbnailUploadResponse(BaseModel):
    upload_url: str
    thumbnail_path: str
    expires_in: int


class VideoMessageResponse(BaseModel):
    message: str


class LabelResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    description: str | None


class VideoLabelsResponse(BaseModel):
    video_id: UUID
    labels: list[LabelResponse]


class VideoReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    video_id: UUID
    violation_type: VideoViolationType
    detail: str | None
    status: ReportStatus
    created_at: datetime


class VideoReportListResponse(BaseModel):
    items: list[VideoReportResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class VideoAppealResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    video_id: UUID
    detail: str
    status: AppealStatus
    created_at: datetime


class VideoAppealListResponse(BaseModel):
    items: list[VideoAppealResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class VideoAIEvidenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    start_time_ms: int
    end_time_ms: int
    max_score: Decimal


class VideoAIModerationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    category: AIModerationCategory
    status: AIModerationStatus
    max_score: Decimal | None
    created_at: datetime
    evidences: list[VideoAIEvidenceResponse]

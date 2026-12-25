from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.core.enums import (
    AIModerationCategory,
    AIModerationStatus,
    AppealDecisionStatus,
    AppealStatus,
    ModerationStatus,
    ReportResolutionStatus,
    ReportStatus,
    UserModerationActionType,
    UserRole,
    UserSuspensionDuration,
    VideoStatus,
    VideoViolationType,
    VideoVisibility,
)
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


class ModerationVideoInfoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID
    owner: ModerationUserResponse
    caption: str | None
    status: VideoStatus
    visibility: VideoVisibility
    thumbnail_url: str | None = None


class ModerationReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    video_id: UUID
    reporter_id: UUID | None
    reporter: ModerationUserResponse | None
    violation_type: VideoViolationType
    detail: str | None
    status: ReportStatus
    created_at: datetime
    video: ModerationVideoInfoResponse


class ModerationReportListResponse(BaseModel):
    items: list[ModerationReportResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ModerationReportUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ReportResolutionStatus


class ModerationAppealResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    video_id: UUID
    appellant_id: UUID
    appellant: ModerationUserResponse
    moderator_id: UUID | None
    moderator: ModerationUserResponse | None
    detail: str
    status: AppealStatus
    decision_reason: str | None
    created_at: datetime
    decided_at: datetime | None
    video: ModerationVideoInfoResponse


class ModerationAppealListResponse(BaseModel):
    items: list[ModerationAppealResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ModerationAppealUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: AppealDecisionStatus
    decision_reason: NonEmptyStr | None = None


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


class ModerationVideoReportItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    video_id: UUID
    reporter_id: UUID | None
    reporter: ModerationUserResponse | None
    violation_type: VideoViolationType
    detail: str | None
    status: ReportStatus
    created_at: datetime


class ModerationReportedVideoItemResponse(BaseModel):
    video: ModerationVideoResponse
    report_count: int
    latest_reported_at: datetime
    reports: list[ModerationVideoReportItemResponse]


class ModerationReportedVideoListResponse(BaseModel):
    items: list[ModerationReportedVideoItemResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ModerationBulkReportUpdateResponse(BaseModel):
    video_id: UUID
    status: ReportStatus
    updated_count: int
    video_status: VideoStatus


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


class ModerationAIEvidenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    start_time_ms: int
    end_time_ms: int
    max_score: Decimal


class ModerationAIResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    category: AIModerationCategory
    status: AIModerationStatus
    model_version: str
    max_score: Decimal | None
    review_threshold: Decimal
    block_threshold: Decimal
    created_at: datetime
    evidences: list[ModerationAIEvidenceResponse]



class UserModerationActionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: NonEmptyStr
    video_id: UUID | None = None
    comment_id: UUID | None = None


class UserModerationWarningCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: NonEmptyStr
    video_id: UUID | None = None
    comment_id: UUID | None = None


class UserModerationSuspensionCreateRequest(UserModerationActionCreateRequest):
    duration_days: UserSuspensionDuration


class ModerationTargetUserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    username: str
    display_name: str
    avatar_url: str | None
    role: UserRole


class UserModerationActionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    moderator_id: UUID | None
    moderator: ModerationUserResponse | None
    action_type: UserModerationActionType
    reason: str
    video_id: UUID | None
    comment_id: UUID | None
    expires_at: datetime | None
    created_at: datetime


class UserModerationHistoryResponse(BaseModel):
    user: ModerationTargetUserResponse
    items: list[UserModerationActionResponse]
    total: int
    page: int
    page_size: int
    total_pages: int

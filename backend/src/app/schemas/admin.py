from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.enums import (
    AdminAssignableRole,
    AIModerationCategory,
    AIModerationStatus,
    AuditAction,
    AuditTargetType,
    JobName,
    JobStatus,
    UserModerationActionType,
    UserRole,
    VideoStatus,
    WorkerStatus,
    WorkerType,
)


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


class AdminUserActivityStatsResponse(BaseModel):
    videos_by_status: dict[VideoStatus, int]
    deleted_videos: int
    video_views: int
    video_likes_received: int
    video_comments_received: int
    comments_written: int
    video_likes_given: int
    bookmarks: int
    followers: int
    following: int
    reports_submitted: int
    video_reports_received: int
    comment_reports_received: int
    appeals_submitted: int
    moderation_actions: int


class AdminUserModerationActionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    action_type: UserModerationActionType
    reason: str
    video_id: UUID | None
    comment_id: UUID | None
    expires_at: datetime | None
    created_at: datetime
    moderator_username: str | None = None


class AdminUserDetailsResponse(BaseModel):
    user: AdminUserResponse
    activity: AdminUserActivityStatsResponse
    moderation_actions: list[AdminUserModerationActionResponse]
    moderation_actions_total: int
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


class AdminJobBulkRetryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_name: JobName | None = None


class AdminJobBulkRetryResponse(BaseModel):
    message: str
    retried_count: int
    retried_video_count: int
    job_ids: list[UUID]


class ModeratorActivityStatsResponse(BaseModel):
    moderator_id: UUID
    moderator_username: str
    total_actions: int
    claimed_videos: int
    released_videos: int
    approved_videos: int
    rejected_videos: int
    removed_comments: int
    resolved_reports: int
    dismissed_reports: int
    approved_appeals: int
    rejected_appeals: int
    warnings_sent: int
    suspensions_issued: int


class AdminDashboardStatsResponse(BaseModel):
    total_users: int
    active_users: int
    total_videos: int
    published_videos: int
    pending_review_videos: int
    open_video_reports: int
    open_comment_reports: int
    open_appeals: int
    moderators: list[ModeratorActivityStatsResponse]


class AdminAnalyticsSeriesPoint(BaseModel):
    period_start: datetime
    videos_created: int = 0
    videos_published: int = 0
    users_registered: int = 0
    active_viewers: int = 0
    views: int = 0
    qualified_views: int = 0
    likes: int = 0
    comments: int = 0
    follows: int = 0
    ai_allow: int = 0
    ai_review: int = 0
    ai_block: int = 0
    ai_failed: int = 0
    moderator_approved: int = 0
    moderator_rejected: int = 0


class AdminAnalyticsLabelRank(BaseModel):
    id: UUID
    name: str
    score: float


class AdminAnalyticsVideoRank(BaseModel):
    id: UUID
    caption: str | None
    score: float


class AdminAnalyticsUserRank(BaseModel):
    id: UUID
    username: str
    display_name: str
    value: float


class AdminAnalyticsSystemHealth(BaseModel):
    online_workers: int
    total_workers: int
    pending_jobs: int
    running_jobs: int
    failed_jobs: int
    published_videos_without_embeddings: int
    embedding_coverage_percent: float


class AdminAnalyticsResponse(BaseModel):
    period: str
    from_date: datetime
    to_date: datetime
    series: list[AdminAnalyticsSeriesPoint]
    totals: AdminAnalyticsSeriesPoint
    average_videos_per_active_user: float
    top_labels: list[AdminAnalyticsLabelRank]
    top_videos: list[AdminAnalyticsVideoRank]
    top_users_by_followers: list[AdminAnalyticsUserRank]
    top_users_by_interactions: list[AdminAnalyticsUserRank]
    system_health: AdminAnalyticsSystemHealth


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    actor_id: UUID
    actor_role: UserRole
    actor_username: str
    action: AuditAction
    target_type: AuditTargetType
    target_id: UUID
    details: dict[str, Any] | None
    created_at: datetime


class AuditLogListResponse(BaseModel):
    items: list[AuditLogResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class AdminWorkerNodeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    instance_id: str
    worker_type: WorkerType
    hostname: str
    pid: int
    queue_name: str
    status: WorkerStatus
    is_online: bool
    active_jobs_count: int
    max_jobs: int
    processed_jobs_count: int
    current_job_id: str | None
    started_at: datetime
    last_heartbeat_at: datetime


class AdminWorkerTypeSummaryResponse(BaseModel):
    worker_type: WorkerType
    online_count: int
    busy_count: int
    idle_count: int
    offline_count: int


class AdminWorkerListResponse(BaseModel):
    heartbeat_interval_seconds: int
    heartbeat_timeout_seconds: int
    total_online: int
    busy_count: int
    idle_count: int
    offline_count: int
    by_type: list[AdminWorkerTypeSummaryResponse]
    items: list[AdminWorkerNodeResponse]

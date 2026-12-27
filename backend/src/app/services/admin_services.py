from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import and_, case, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ColumnElement, Select

from app.core.config import settings
from app.core.constants import VIDEO_PROCESSING_TASK, VIETNAM_TIMEZONE
from app.core.enums import (
    AIModerationStatus,
    AppealStatus,
    AuditAction,
    AuditTargetType,
    JobName,
    JobStatus,
    ModerationStatus,
    NotificationCategory,
    NotificationType,
    OutboxEventStatus,
    ReportStatus,
    UserRole,
    VideoStatus,
    VideoTrackingActionType,
    VideoVisibility,
    WorkerStatus,
    WorkerType,
)
from app.core.exceptions import (
    AdminJobNotFoundException,
    AdminJobRetryNotAllowedException,
    PermissionDeniedException,
    StorageError,
    UserNotFoundException,
    VideoNotFoundException,
)
from app.core.messages import VideoMessage
from app.models.ai_moderation import AIModeration
from app.models.ai_moderation_evidence import AIModerationEvidence
from app.models.audit_log import AuditLog
from app.models.label import Label
from app.models.moderation_review import ModerationReview
from app.models.outbox_event import OutboxEvent
from app.models.user import User
from app.models.user_follow import UserFollow
from app.models.user_moderation_action import UserModerationAction
from app.models.video import Video
from app.models.video_appeal import VideoAppeal
from app.models.video_bookmark import VideoBookmark
from app.models.video_comment import VideoComment
from app.models.video_comment_report import VideoCommentReport
from app.models.video_embedding import VideoEmbedding
from app.models.video_job import VideoJob
from app.models.video_label import VideoLabel
from app.models.video_like import VideoLike
from app.models.video_report import VideoReport
from app.models.video_tracking_log import VideoTrackingLog
from app.repositories.ai_moderation import AIModerationRepository
from app.repositories.audit_log import AuditLogRepository
from app.repositories.base import Page
from app.repositories.outbox_event import OutboxEventRepository
from app.repositories.refresh_token_family import RefreshTokenFamilyRepository
from app.repositories.user import UserRepository
from app.repositories.user_moderation_action import UserModerationActionRepository
from app.repositories.video import VideoRepository
from app.repositories.video_appeal import VideoAppealRepository
from app.repositories.video_comment_report import VideoCommentReportRepository
from app.repositories.video_job import VideoJobRepository
from app.repositories.video_report import VideoReportRepository
from app.repositories.worker_node import WorkerNodeRepository
from app.schemas.admin import AdminUserUpdateRequest
from app.services.ai_moderation_services import AI_JOB_CONFIG
from app.services.avatar_services import (
    get_avatar_download_urls as get_signed_avatar_download_urls,
)
from app.services.notification_services import NotificationService
from app.services.redis_services import RedisService
from app.services.storage_services import StorageService
from app.services.video_tracking_services import VideoFeedIndexService
from app.services.worker_heartbeat_services import resolve_worker_node_online_state


def _shift_month_start(value: datetime, months: int) -> datetime:
    month_index = value.year * 12 + value.month - 1 + months
    year, month = divmod(month_index, 12)
    return value.replace(year=year, month=month + 1, day=1)


def _analytics_buckets(
    period: str,
    now: datetime,
) -> list[tuple[datetime, datetime]]:
    if period == "day":
        current_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        first_start = current_start - timedelta(days=29)
        return [
            (
                first_start + timedelta(days=index),
                first_start + timedelta(days=index + 1),
            )
            for index in range(30)
        ]

    if period == "week":
        current_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        current_start -= timedelta(days=current_start.weekday())
        first_start = current_start - timedelta(weeks=11)
        return [
            (
                first_start + timedelta(weeks=index),
                first_start + timedelta(weeks=index + 1),
            )
            for index in range(12)
        ]

    if period == "month":
        current_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        first_start = _shift_month_start(current_start, -11)
        starts = [_shift_month_start(first_start, index) for index in range(12)]
        return [(start, _shift_month_start(start, 1)) for start in starts]

    current_start = now.replace(
        month=1,
        day=1,
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    )
    first_start = current_start.replace(year=current_start.year - 4)
    return [
        (
            first_start.replace(year=first_start.year + index),
            first_start.replace(year=first_start.year + index + 1),
        )
        for index in range(5)
    ]


class AdminService:
    def __init__(
        self,
        db: AsyncSession,
        storage_service: StorageService,
        redis_service: RedisService | None = None,
    ) -> None:
        self.db = db
        self.storage_service = storage_service
        self.feed_index_service = (
            VideoFeedIndexService(redis_service) if redis_service is not None else None
        )
        self.notification_service = NotificationService(
            db,
            storage_service=storage_service,
            redis_service=redis_service,
        )
        self.user_repo = UserRepository(db)
        self.user_moderation_action_repo = UserModerationActionRepository(db)
        self.video_repo = VideoRepository(db)
        self.video_job_repo = VideoJobRepository(db)
        self.ai_moderation_repo = AIModerationRepository(db)
        self.outbox_repo = OutboxEventRepository(db)
        self.audit_repo = AuditLogRepository(db)
        self.video_report_repo = VideoReportRepository(db)
        self.comment_report_repo = VideoCommentReportRepository(db)
        self.appeal_repo = VideoAppealRepository(db)
        self.refresh_token_family_repo = RefreshTokenFamilyRepository(db)
        self.worker_node_repo = WorkerNodeRepository(db)

    async def get_avatar_download_urls(
        self,
        avatar_urls: list[str | None],
    ) -> list[str | None]:
        return await get_signed_avatar_download_urls(
            storage_service=self.storage_service,
            avatar_urls=avatar_urls,
        )

    async def get_dashboard_stats(self) -> dict[str, object]:
        return {
            "total_users": await self.user_repo.count([User.deleted_at.is_(None)]),
            "active_users": await self.user_repo.count(
                [
                    User.deleted_at.is_(None),
                    User.is_active.is_(True),
                ]
            ),
            "total_videos": await self.video_repo.count([Video.deleted_at.is_(None)]),
            "published_videos": await self.video_repo.count(
                [
                    Video.deleted_at.is_(None),
                    Video.status == VideoStatus.PUBLISHED,
                ]
            ),
            "pending_review_videos": await self.video_repo.count(
                [
                    Video.deleted_at.is_(None),
                    Video.status == VideoStatus.PENDING_REVIEW,
                ]
            ),
            "open_video_reports": await self.video_report_repo.count(
                [VideoReport.status == ReportStatus.OPEN]
            ),
            "open_comment_reports": await self.comment_report_repo.count(
                [VideoCommentReport.status == ReportStatus.OPEN]
            ),
            "open_appeals": await self.appeal_repo.count(
                [VideoAppeal.status == AppealStatus.OPEN]
            ),
            "moderators": [
                asdict(stats) for stats in await self.audit_repo.get_moderator_stats()
            ],
        }

    async def get_analytics(self, period: str) -> dict[str, object]:
        now = datetime.now(VIETNAM_TIMEZONE)
        local_buckets = _analytics_buckets(period, now)
        from_date = local_buckets[0][0]
        utc_from_date = from_date.astimezone(timezone.utc)
        utc_now = now.astimezone(timezone.utc)
        buckets = [
            (start.astimezone(timezone.utc), end.astimezone(timezone.utc))
            for start, end in local_buckets
        ]
        series = [
            {
                "period_start": start,
                "videos_created": 0,
                "videos_published": 0,
                "users_registered": 0,
                "active_viewers": 0,
                "views": 0,
                "qualified_views": 0,
                "likes": 0,
                "comments": 0,
                "follows": 0,
                "ai_allow": 0,
                "ai_review": 0,
                "ai_block": 0,
                "ai_failed": 0,
                "moderator_approved": 0,
                "moderator_rejected": 0,
            }
            for start, _ in local_buckets
        ]
        metric_names = tuple(key for key in series[0] if key != "period_start")

        def period_index(column: ColumnElement[Any]) -> ColumnElement[Any]:
            return case(
                *[
                    (and_(column >= start, column < end), index)
                    for index, (start, end) in enumerate(buckets)
                ],
                else_=None,
            )

        async def apply_grouped_counts(
            statement: Select[Any],
            fields: tuple[str, ...],
        ) -> None:
            result = await self.db.execute(statement)
            for row in result.all():
                index = int(row[0])
                for field, value in zip(fields, row[1:], strict=True):
                    series[index][field] = int(value or 0)

        created_bucket = period_index(Video.created_at)
        await apply_grouped_counts(
            select(created_bucket, func.count(Video.id))
            .where(
                Video.created_at >= utc_from_date,
                Video.created_at < utc_now,
                Video.deleted_at.is_(None),
            )
            .group_by(created_bucket),
            ("videos_created",),
        )

        published_bucket = period_index(Video.published_at)
        await apply_grouped_counts(
            select(published_bucket, func.count(Video.id))
            .where(
                Video.published_at >= utc_from_date,
                Video.published_at < utc_now,
                Video.deleted_at.is_(None),
            )
            .group_by(published_bucket),
            ("videos_published",),
        )

        users_bucket = period_index(User.created_at)
        await apply_grouped_counts(
            select(users_bucket, func.count(User.id))
            .where(
                User.created_at >= utc_from_date,
                User.created_at < utc_now,
                User.deleted_at.is_(None),
            )
            .group_by(users_bucket),
            ("users_registered",),
        )

        ai_bucket = period_index(AIModeration.created_at)
        ai_status_fields = (
            ("ai_allow", AIModerationStatus.ALLOW),
            ("ai_review", AIModerationStatus.REVIEW),
            ("ai_block", AIModerationStatus.BLOCK),
            ("ai_failed", AIModerationStatus.FAILED),
        )
        await apply_grouped_counts(
            select(
                ai_bucket,
                *[
                    func.sum(case((AIModeration.status == status, 1), else_=0))
                    for _, status in ai_status_fields
                ],
            )
            .where(
                AIModeration.created_at >= utc_from_date,
                AIModeration.created_at < utc_now,
            )
            .group_by(ai_bucket),
            tuple(field for field, _ in ai_status_fields),
        )

        review_bucket = period_index(ModerationReview.created_at)
        review_status_fields = (
            ("moderator_approved", ModerationStatus.APPROVE),
            ("moderator_rejected", ModerationStatus.REJECT),
        )
        await apply_grouped_counts(
            select(
                review_bucket,
                *[
                    func.sum(case((ModerationReview.status == status, 1), else_=0))
                    for _, status in review_status_fields
                ],
            )
            .where(
                ModerationReview.created_at >= utc_from_date,
                ModerationReview.created_at < utc_now,
            )
            .group_by(review_bucket),
            tuple(field for field, _ in review_status_fields),
        )

        tracking_bucket = period_index(VideoTrackingLog.created_at)
        action_fields = (
            ("views", VideoTrackingActionType.VIEW),
            ("likes", VideoTrackingActionType.LIKE),
            ("comments", VideoTrackingActionType.COMMENT),
            ("follows", VideoTrackingActionType.FOLLOW),
        )
        await apply_grouped_counts(
            select(
                tracking_bucket,
                *[
                    func.sum(case((VideoTrackingLog.action_type == action, 1), else_=0))
                    for _, action in action_fields
                ],
                func.count(
                    func.distinct(
                        case(
                            (
                                VideoTrackingLog.action_type
                                == VideoTrackingActionType.VIEW,
                                VideoTrackingLog.user_id,
                            ),
                            else_=None,
                        )
                    )
                ),
            )
            .where(
                VideoTrackingLog.created_at >= utc_from_date,
                VideoTrackingLog.created_at < utc_now,
            )
            .group_by(tracking_bucket),
            (
                *(field for field, _ in action_fields),
                "active_viewers",
            ),
        )

        qualified_bucket = period_index(VideoTrackingLog.created_at)
        qualified_view = and_(
            VideoTrackingLog.action_type == VideoTrackingActionType.VIEW,
            Video.video_duration_ms.is_not(None),
            Video.video_duration_ms > 0,
            VideoTrackingLog.watch_time >= Video.video_duration_ms * 0.3,
        )
        await apply_grouped_counts(
            select(
                qualified_bucket,
                func.sum(case((qualified_view, 1), else_=0)),
            )
            .join(Video, Video.id == VideoTrackingLog.video_id)
            .where(
                VideoTrackingLog.created_at >= utc_from_date,
                VideoTrackingLog.created_at < utc_now,
                VideoTrackingLog.video_id.is_not(None),
            )
            .group_by(qualified_bucket),
            ("qualified_views",),
        )

        total_active_viewers = await self.db.scalar(
            select(func.count(func.distinct(VideoTrackingLog.user_id))).where(
                VideoTrackingLog.action_type == VideoTrackingActionType.VIEW,
                VideoTrackingLog.created_at >= utc_from_date,
                VideoTrackingLog.created_at < utc_now,
            )
        )
        watched_videos_by_user = (
            select(
                VideoTrackingLog.user_id,
                func.count(func.distinct(VideoTrackingLog.video_id)).label(
                    "video_count"
                ),
            )
            .where(
                VideoTrackingLog.action_type == VideoTrackingActionType.VIEW,
                VideoTrackingLog.video_id.is_not(None),
                VideoTrackingLog.created_at >= utc_from_date,
                VideoTrackingLog.created_at < utc_now,
            )
            .group_by(VideoTrackingLog.user_id)
            .subquery()
        )
        average_videos_per_active_user = await self.db.scalar(
            select(func.avg(watched_videos_by_user.c.video_count))
        )

        interaction_score = case(
            (VideoTrackingLog.action_type == VideoTrackingActionType.VIEW, 1),
            (VideoTrackingLog.action_type == VideoTrackingActionType.LIKE, 3),
            (VideoTrackingLog.action_type == VideoTrackingActionType.COMMENT, 5),
            (VideoTrackingLog.action_type == VideoTrackingActionType.FOLLOW, 8),
            else_=0,
        )
        top_labels_result = await self.db.execute(
            select(
                Label.id,
                Label.name,
                func.sum(interaction_score).label("score"),
            )
            .select_from(VideoTrackingLog)
            .join(Video, Video.id == VideoTrackingLog.video_id)
            .join(VideoLabel, VideoLabel.video_id == Video.id)
            .join(Label, Label.id == VideoLabel.label_id)
            .where(
                VideoTrackingLog.created_at >= utc_from_date,
                VideoTrackingLog.created_at < utc_now,
                Video.deleted_at.is_(None),
                Video.visibility == VideoVisibility.PUBLIC,
                Video.status == VideoStatus.PUBLISHED,
            )
            .group_by(Label.id, Label.name)
            .order_by(func.sum(interaction_score).desc(), Label.name.asc())
            .limit(10)
        )
        top_videos_result = await self.db.execute(
            select(
                Video.id,
                Video.caption,
                func.sum(interaction_score).label("score"),
            )
            .select_from(VideoTrackingLog)
            .join(Video, Video.id == VideoTrackingLog.video_id)
            .where(
                VideoTrackingLog.created_at >= utc_from_date,
                VideoTrackingLog.created_at < utc_now,
                Video.deleted_at.is_(None),
                Video.visibility == VideoVisibility.PUBLIC,
                Video.status == VideoStatus.PUBLISHED,
            )
            .group_by(Video.id, Video.caption)
            .order_by(func.sum(interaction_score).desc(), Video.id.asc())
            .limit(10)
        )
        top_users_by_interactions_result = await self.db.execute(
            select(
                User.id,
                User.username,
                User.display_name,
                func.sum(interaction_score).label("value"),
            )
            .select_from(VideoTrackingLog)
            .join(User, User.id == VideoTrackingLog.user_id)
            .where(
                VideoTrackingLog.created_at >= utc_from_date,
                VideoTrackingLog.created_at < utc_now,
                User.deleted_at.is_(None),
            )
            .group_by(User.id, User.username, User.display_name)
            .order_by(func.sum(interaction_score).desc(), User.username.asc())
            .limit(10)
        )
        top_users_by_followers_result = await self.db.execute(
            select(
                User.id,
                User.username,
                User.display_name,
                func.count(UserFollow.follower_id).label("value"),
            )
            .select_from(User)
            .join(UserFollow, UserFollow.following_id == User.id)
            .where(User.deleted_at.is_(None))
            .group_by(User.id, User.username, User.display_name)
            .order_by(func.count(UserFollow.follower_id).desc(), User.username.asc())
            .limit(10)
        )

        worker_nodes = await self.worker_node_repo.list_all()
        online_workers = sum(
            resolve_worker_node_online_state(
                node=node,
                now=now,
                timeout_seconds=settings.worker_heartbeat_timeout_seconds,
            )[1]
            for node in worker_nodes
        )
        pending_jobs = await self.db.scalar(
            select(func.count())
            .select_from(VideoJob)
            .where(VideoJob.status == JobStatus.PENDING)
        )
        running_jobs = await self.db.scalar(
            select(func.count())
            .select_from(VideoJob)
            .where(VideoJob.status == JobStatus.RUNNING)
        )
        failed_jobs = await self.db.scalar(
            select(func.count())
            .select_from(VideoJob)
            .where(VideoJob.status == JobStatus.FAILED)
        )
        published_videos = await self.db.scalar(
            select(func.count())
            .select_from(Video)
            .where(
                Video.deleted_at.is_(None),
                Video.status == VideoStatus.PUBLISHED,
            )
        )
        published_embeddings = await self.db.scalar(
            select(func.count())
            .select_from(VideoEmbedding)
            .join(Video, Video.id == VideoEmbedding.video_id)
            .where(
                Video.deleted_at.is_(None),
                Video.status == VideoStatus.PUBLISHED,
                VideoEmbedding.model_name == settings.embedding_model_name,
            )
        )
        published_videos_count = int(published_videos or 0)
        published_embeddings_count = int(published_embeddings or 0)

        totals: dict[str, object] = {
            "period_start": from_date,
            **{
                field: sum(int(point[field]) for point in series)
                for field in metric_names
            },
            "active_viewers": int(total_active_viewers or 0),
        }
        return {
            "period": period,
            "from_date": from_date,
            "to_date": now,
            "series": series,
            "totals": totals,
            "average_videos_per_active_user": round(
                float(average_videos_per_active_user or 0),
                2,
            ),
            "top_labels": [
                {"id": row.id, "name": row.name, "score": float(row.score or 0)}
                for row in top_labels_result
            ],
            "top_videos": [
                {"id": row.id, "caption": row.caption, "score": float(row.score or 0)}
                for row in top_videos_result
            ],
            "top_users_by_followers": [
                {
                    "id": row.id,
                    "username": row.username,
                    "display_name": row.display_name,
                    "value": float(row.value or 0),
                }
                for row in top_users_by_followers_result
            ],
            "top_users_by_interactions": [
                {
                    "id": row.id,
                    "username": row.username,
                    "display_name": row.display_name,
                    "value": float(row.value or 0),
                }
                for row in top_users_by_interactions_result
            ],
            "system_health": {
                "online_workers": int(online_workers),
                "total_workers": len(worker_nodes),
                "pending_jobs": int(pending_jobs or 0),
                "running_jobs": int(running_jobs or 0),
                "failed_jobs": int(failed_jobs or 0),
                "published_videos_without_embeddings": max(
                    published_videos_count - published_embeddings_count,
                    0,
                ),
                "embedding_coverage_percent": (
                    round(
                        published_embeddings_count / published_videos_count * 100,
                        2,
                    )
                    if published_videos_count
                    else 100.0
                ),
            },
        }

    async def list_audit_logs(
        self,
        page: int,
        page_size: int,
        actor_id: UUID | None,
        actor_role: UserRole | None,
        action: AuditAction | None,
        target_type: AuditTargetType | None,
        target_id: UUID | None,
        from_date: datetime | None,
        to_date: datetime | None,
    ) -> Page[AuditLog]:
        return await self.audit_repo.get_with_filters(
            page=page,
            page_size=page_size,
            actor_id=actor_id,
            actor_role=actor_role,
            action=action,
            target_type=target_type,
            target_id=target_id,
            from_date=from_date,
            to_date=to_date,
        )

    async def list_users(
        self,
        actor: User,
        page: int,
        page_size: int,
        search: str | None,
        role: UserRole | None,
        is_active: bool | None,
    ) -> Page[User]:
        conditions = []

        if actor.role == UserRole.ADMIN:
            conditions.append(User.role != UserRole.SUPER_ADMIN)

        if role is not None:
            conditions.append(User.role == role)

        if is_active is not None:
            conditions.append(User.is_active.is_(is_active))

        if search is not None and search.strip():
            search_pattern = f"%{search.strip()}%"
            conditions.append(
                or_(
                    User.email.ilike(search_pattern),
                    User.username.ilike(search_pattern),
                    User.display_name.ilike(search_pattern),
                )
            )

        return await self.user_repo.get_with_pagination(
            page=page,
            page_size=page_size,
            order_by=[User.created_at.desc(), User.id.desc()],
            conditions=conditions,
        )

    async def get_user(self, user_id: UUID, actor: User) -> User:
        user = await self.user_repo.get_by_id(user_id)
        if user is None:
            raise UserNotFoundException()
        if actor.role == UserRole.ADMIN and user.role == UserRole.SUPER_ADMIN:
            raise PermissionDeniedException()
        return user

    async def get_user_details(
        self,
        user_id: UUID,
        actor: User,
        page: int,
        page_size: int,
    ) -> tuple[
        User,
        dict[str, int | dict[VideoStatus, int]],
        Page[UserModerationAction],
    ]:
        user = await self.get_user(user_id=user_id, actor=actor)

        def count_rows(model, *conditions):
            return (
                select(func.count())
                .select_from(model)
                .where(*conditions)
                .scalar_subquery()
            )

        activity_stmt = select(
            func.coalesce(
                select(func.sum(Video.view_count))
                .where(Video.owner_id == user_id)
                .scalar_subquery(),
                0,
            ).label("video_views"),
            count_rows(
                Video, Video.owner_id == user_id, Video.deleted_at.is_not(None)
            ).label("deleted_videos"),
            (
                select(func.count())
                .select_from(VideoLike)
                .join(Video, VideoLike.video_id == Video.id)
                .where(Video.owner_id == user_id)
                .scalar_subquery()
                .label("video_likes_received")
            ),
            (
                select(func.count())
                .select_from(VideoComment)
                .join(Video, VideoComment.video_id == Video.id)
                .where(Video.owner_id == user_id)
                .scalar_subquery()
                .label("video_comments_received")
            ),
            count_rows(VideoComment, VideoComment.author_id == user_id).label(
                "comments_written"
            ),
            count_rows(VideoLike, VideoLike.user_id == user_id).label(
                "video_likes_given"
            ),
            count_rows(VideoBookmark, VideoBookmark.user_id == user_id).label(
                "bookmarks"
            ),
            count_rows(UserFollow, UserFollow.following_id == user_id).label(
                "followers"
            ),
            count_rows(UserFollow, UserFollow.follower_id == user_id).label(
                "following"
            ),
            count_rows(VideoReport, VideoReport.reporter_id == user_id).label(
                "video_reports_submitted"
            ),
            count_rows(
                VideoCommentReport,
                VideoCommentReport.reporter_id == user_id,
            ).label("comment_reports_submitted"),
            (
                select(func.count())
                .select_from(VideoReport)
                .join(Video, VideoReport.video_id == Video.id)
                .where(Video.owner_id == user_id)
                .scalar_subquery()
                .label("video_reports_received")
            ),
            (
                select(func.count())
                .select_from(VideoCommentReport)
                .join(VideoComment, VideoCommentReport.comment_id == VideoComment.id)
                .where(VideoComment.author_id == user_id)
                .scalar_subquery()
                .label("comment_reports_received")
            ),
            count_rows(VideoAppeal, VideoAppeal.appellant_id == user_id).label(
                "appeals_submitted"
            ),
            count_rows(
                UserModerationAction,
                UserModerationAction.user_id == user_id,
            ).label("moderation_actions"),
        )
        activity_row = (await self.db.execute(activity_stmt)).mappings().one()

        video_status_stmt = (
            select(Video.status, func.count())
            .where(Video.owner_id == user_id)
            .group_by(Video.status)
        )
        videos_by_status = {status: 0 for status in VideoStatus}
        for status, count in (await self.db.execute(video_status_stmt)).all():
            videos_by_status[status] = count

        actions = await self.user_moderation_action_repo.get_user_history(
            user_id=user_id,
            page=page,
            page_size=page_size,
        )
        activity = {
            "videos_by_status": videos_by_status,
            "deleted_videos": activity_row["deleted_videos"],
            "video_views": activity_row["video_views"],
            "video_likes_received": activity_row["video_likes_received"],
            "video_comments_received": activity_row["video_comments_received"],
            "comments_written": activity_row["comments_written"],
            "video_likes_given": activity_row["video_likes_given"],
            "bookmarks": activity_row["bookmarks"],
            "followers": activity_row["followers"],
            "following": activity_row["following"],
            "reports_submitted": (
                activity_row["video_reports_submitted"]
                + activity_row["comment_reports_submitted"]
            ),
            "video_reports_received": activity_row["video_reports_received"],
            "comment_reports_received": activity_row["comment_reports_received"],
            "appeals_submitted": activity_row["appeals_submitted"],
            "moderation_actions": activity_row["moderation_actions"],
        }
        return user, activity, actions

    async def update_user(
        self,
        user_id: UUID,
        actor: User,
        payload: AdminUserUpdateRequest,
    ) -> User:
        update_data = payload.model_dump(exclude_unset=True)
        user = await self.user_repo.get_by_id_for_update(user_id)
        if user is None:
            raise UserNotFoundException()

        if user.role == UserRole.SUPER_ADMIN:
            if actor.id != user.id or actor.role != UserRole.SUPER_ADMIN:
                raise PermissionDeniedException()
            if (
                update_data.get("role", UserRole.SUPER_ADMIN) != UserRole.SUPER_ADMIN
                or update_data.get("is_active", True) is False
            ):
                raise PermissionDeniedException()
        elif (
            actor.role == UserRole.ADMIN
            and user.role == UserRole.ADMIN
            and actor.id != user.id
        ):
            raise PermissionDeniedException()

        requested_role = update_data.get("role")
        if requested_role is not None:
            update_data["role"] = UserRole(requested_role.value)

        if not update_data:
            return user

        changes = {
            key: {
                "before": (
                    getattr(user, key).value
                    if hasattr(getattr(user, key), "value")
                    else getattr(user, key)
                ),
                "after": value.value if hasattr(value, "value") else value,
            }
            for key, value in update_data.items()
        }

        try:
            await self.user_repo.update(user, update_data)
            await self.audit_repo.create(
                {
                    "actor_id": actor.id,
                    "actor_role": actor.role,
                    "actor_username": actor.username,
                    "action": AuditAction.USER_UPDATED,
                    "target_type": AuditTargetType.USER,
                    "target_id": user.id,
                    "details": {"changes": changes},
                }
            )
            await self.db.commit()
            await self.db.refresh(user)
        except Exception:
            await self.db.rollback()
            raise

        return user

    async def delete_user(self, user_id: UUID, actor: User) -> None:
        user = await self.user_repo.get_by_id_for_update(user_id)
        if user is None or user.deleted_at is not None:
            raise UserNotFoundException()

        if user.role == UserRole.SUPER_ADMIN:
            raise PermissionDeniedException()

        if (
            actor.role == UserRole.ADMIN
            and user.role == UserRole.ADMIN
            and actor.id != user.id
        ):
            raise PermissionDeniedException()

        try:
            deleted_at = datetime.now(timezone.utc)
            user.deleted_at = deleted_at
            user.is_active = False
            user.token_version += 1
            await self.refresh_token_family_repo.revoke_all_by_user(
                user_id=user.id,
                revoked_at=deleted_at,
            )
            await self.audit_repo.create(
                {
                    "actor_id": actor.id,
                    "actor_role": actor.role,
                    "actor_username": actor.username,
                    "action": AuditAction.USER_DELETED,
                    "target_type": AuditTargetType.USER,
                    "target_id": user.id,
                }
            )
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

    async def delete_video(self, video_id: UUID, actor: User) -> None:
        video = await self.video_repo.get_by_id_for_update(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()

        video_id = video.id
        prefixes = (f"raw/{video_id}/", f"hls/{video_id}/")
        object_keys: list[str] = []

        for prefix in prefixes:
            objects = await self.storage_service.list_files(prefix=prefix)
            object_keys.extend(item["key"] for item in objects)

        if object_keys:
            failed_keys = await self.storage_service.delete_files_batch(object_keys)
            if failed_keys:
                raise StorageError(VideoMessage.STORAGE_DELETE_FAILED.value)

        notify_owner_id = video.owner_id if video.owner_id != actor.id else None
        video_caption = video.caption
        try:
            video.deleted_at = datetime.now(timezone.utc)
            await self.audit_repo.create(
                {
                    "actor_id": actor.id,
                    "actor_role": actor.role,
                    "actor_username": actor.username,
                    "action": AuditAction.VIDEO_DELETED,
                    "target_type": AuditTargetType.VIDEO,
                    "target_id": video.id,
                }
            )
            if notify_owner_id is not None:
                label = (
                    f'video "{video_caption[:80]}"'
                    if video_caption and video_caption.strip()
                    else "một video của bạn"
                )
                await self.notification_service.create_notification(
                    recipient_id=notify_owner_id,
                    category=NotificationCategory.MODERATION_AND_VIOLATION,
                    notification_type=NotificationType.VIDEO_DELETED,
                    title="Video đã bị xóa bởi quản trị viên",
                    message=(
                        f"{label.capitalize()} đã bị quản trị viên gỡ khỏi hệ thống "
                        "do vi phạm quy định."
                    ),
                    payload={"video_caption": video_caption[:120]}
                    if video_caption
                    else None,
                )
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        if notify_owner_id is not None:
            await self.notification_service.sync_user_cache(notify_owner_id)
        if self.feed_index_service is not None:
            await self.feed_index_service.remove_video(video_id)

    async def list_jobs(
        self,
        page: int,
        page_size: int,
        job_name: JobName | None,
        status: JobStatus | None,
        video_id: UUID | None,
    ) -> Page[VideoJob]:
        return await self.video_job_repo.get_with_filters(
            page=page,
            page_size=page_size,
            job_name=job_name,
            status=status,
            video_id=video_id,
        )

    async def get_job(
        self,
        job_id: UUID,
    ) -> tuple[VideoJob, AIModeration | None]:
        job = await self.video_job_repo.get_by_id_with_video(job_id)
        if job is None:
            raise AdminJobNotFoundException()

        moderation = None
        if job.job_name in AI_JOB_CONFIG:
            category, model_version, _ = AI_JOB_CONFIG[job.job_name]
            moderation = await self.ai_moderation_repo.get_by_video_category_version(
                video_id=job.video_id,
                category=category,
                model_version=model_version,
            )

        return job, moderation

    async def retry_job(
        self,
        job_id: UUID,
        actor: User,
    ) -> tuple[VideoJob, OutboxEvent]:
        existing_job = await self.video_job_repo.get_by_id(job_id)
        if existing_job is None:
            raise AdminJobNotFoundException()

        try:
            video = await self.video_repo.get_by_id_for_update(existing_job.video_id)
            if video is None:
                raise AdminJobRetryNotAllowedException()

            moderations = await self.ai_moderation_repo.get_by_video_for_update(
                video.id
            )
            job = await self.video_job_repo.get_by_id_for_update(job_id)
            if job is None:
                raise AdminJobNotFoundException()

            if (
                job.video_id != video.id
                or video.deleted_at is not None
                or job.status != JobStatus.FAILED
                or job.job_name == JobName.UPLOADING
            ):
                raise AdminJobRetryNotAllowedException()

            if job.job_name == JobName.TRANSCODING:
                if video.status != VideoStatus.FAILED:
                    raise AdminJobRetryNotAllowedException()
                task_name = VIDEO_PROCESSING_TASK
                video.status = VideoStatus.TRANSCODING
            else:
                if video.status not in {
                    VideoStatus.FAILED,
                    VideoStatus.AI_MODERATING,
                }:
                    raise AdminJobRetryNotAllowedException()

                config = AI_JOB_CONFIG.get(job.job_name)
                if config is None:
                    raise AdminJobRetryNotAllowedException()

                category, model_version, task_name = config
                moderation = next(
                    (
                        item
                        for item in moderations
                        if item.category == category
                        and item.model_version == model_version
                    ),
                    None,
                )
                if moderation is None or moderation.status != AIModerationStatus.FAILED:
                    raise AdminJobRetryNotAllowedException()

                await self.db.execute(
                    delete(AIModerationEvidence).where(
                        AIModerationEvidence.ai_moderation_id == moderation.id,
                    )
                )
                moderation.status = AIModerationStatus.PENDING
                moderation.max_score = None
                video.status = VideoStatus.AI_MODERATING

            await self.outbox_repo.expire_if_active(job.active_outbox_event_id)

            job.status = JobStatus.PENDING
            job.retry_count = 0
            job.error_message = None
            job.started_at = None
            job.completed_at = None

            event = await self.outbox_repo.create(
                {
                    "task_name": task_name,
                    "payload": {
                        "video_id": str(video.id),
                        "video_job_id": str(job.id),
                    },
                    "status": OutboxEventStatus.PENDING,
                }
            )
            job.active_outbox_event_id = event.id
            await self.audit_repo.create(
                {
                    "actor_id": actor.id,
                    "actor_role": actor.role,
                    "actor_username": actor.username,
                    "action": AuditAction.JOB_RETRIED,
                    "target_type": AuditTargetType.VIDEO_JOB,
                    "target_id": job.id,
                    "details": {"job_name": job.job_name.value},
                }
            )
            await self.db.commit()
            await self.db.refresh(job)
            await self.db.refresh(event)
            return job, event
        except Exception:
            await self.db.rollback()
            raise

    async def retry_failed_jobs(
        self,
        actor: User,
        job_name: JobName | None = None,
    ) -> tuple[list[UUID], int]:
        if job_name == JobName.UPLOADING:
            raise AdminJobRetryNotAllowedException()

        candidate_video_ids = await self.video_job_repo.get_retryable_failed_video_ids(
            job_name=job_name
        )
        if not candidate_video_ids:
            return [], 0

        try:
            # Lock order: Video -> AIModeration -> VideoJob.
            videos = await self.video_repo.get_failed_by_ids_for_update(
                candidate_video_ids
            )
            if not videos:
                return [], 0

            locked_video_ids = [video.id for video in videos]
            moderations = await self.ai_moderation_repo.get_by_video_ids_for_update(
                locked_video_ids
            )
            jobs = await self.video_job_repo.get_failed_by_video_ids_for_update(
                locked_video_ids,
                job_name=job_name,
            )

            moderations_by_video: dict[UUID, list[AIModeration]] = {}
            for moderation in moderations:
                moderations_by_video.setdefault(moderation.video_id, []).append(
                    moderation
                )

            jobs_by_video: dict[UUID, list[VideoJob]] = {}
            for job in jobs:
                jobs_by_video.setdefault(job.video_id, []).append(job)

            moderation_ids_to_clear: list[UUID] = []
            outbox_items: list[dict[str, object]] = []
            retried_jobs_for_events: list[VideoJob] = []
            audit_items: list[dict[str, object]] = []
            retried_job_ids: list[UUID] = []
            retried_video_ids: set[UUID] = set()

            for video in videos:
                video_jobs = jobs_by_video.get(video.id, [])
                if not video_jobs:
                    continue

                transcoding_job = next(
                    (
                        item
                        for item in video_jobs
                        if item.job_name == JobName.TRANSCODING
                    ),
                    None,
                )
                if transcoding_job is not None:
                    await self.outbox_repo.expire_if_active(
                        transcoding_job.active_outbox_event_id
                    )
                    transcoding_job.status = JobStatus.PENDING
                    transcoding_job.retry_count = 0
                    transcoding_job.error_message = None
                    transcoding_job.started_at = None
                    transcoding_job.completed_at = None
                    video.status = VideoStatus.TRANSCODING
                    retried_jobs_for_events.append(transcoding_job)
                    outbox_items.append(
                        {
                            "task_name": VIDEO_PROCESSING_TASK,
                            "payload": {
                                "video_id": str(video.id),
                                "video_job_id": str(transcoding_job.id),
                            },
                            "status": OutboxEventStatus.PENDING,
                        }
                    )
                    audit_items.append(
                        {
                            "actor_id": actor.id,
                            "actor_role": actor.role,
                            "actor_username": actor.username,
                            "action": AuditAction.JOB_RETRIED,
                            "target_type": AuditTargetType.VIDEO_JOB,
                            "target_id": transcoding_job.id,
                            "details": {
                                "job_name": transcoding_job.job_name.value,
                                "bulk_retry": True,
                            },
                        }
                    )
                    retried_job_ids.append(transcoding_job.id)
                    retried_video_ids.add(video.id)
                    continue

                video_moderations = moderations_by_video.get(video.id, [])
                video_retried = False
                for job in video_jobs:
                    config = AI_JOB_CONFIG.get(job.job_name)
                    if config is None:
                        continue
                    category, model_version, task_name = config
                    moderation = next(
                        (
                            item
                            for item in video_moderations
                            if item.category == category
                            and item.model_version == model_version
                        ),
                        None,
                    )
                    if (
                        moderation is None
                        or moderation.status != AIModerationStatus.FAILED
                    ):
                        continue

                    await self.outbox_repo.expire_if_active(job.active_outbox_event_id)
                    moderation_ids_to_clear.append(moderation.id)
                    moderation.status = AIModerationStatus.PENDING
                    moderation.max_score = None
                    job.status = JobStatus.PENDING
                    job.retry_count = 0
                    job.error_message = None
                    job.started_at = None
                    job.completed_at = None
                    retried_jobs_for_events.append(job)
                    outbox_items.append(
                        {
                            "task_name": task_name,
                            "payload": {
                                "video_id": str(video.id),
                                "video_job_id": str(job.id),
                            },
                            "status": OutboxEventStatus.PENDING,
                        }
                    )
                    audit_items.append(
                        {
                            "actor_id": actor.id,
                            "actor_role": actor.role,
                            "actor_username": actor.username,
                            "action": AuditAction.JOB_RETRIED,
                            "target_type": AuditTargetType.VIDEO_JOB,
                            "target_id": job.id,
                            "details": {
                                "job_name": job.job_name.value,
                                "bulk_retry": True,
                            },
                        }
                    )
                    retried_job_ids.append(job.id)
                    video_retried = True

                if video_retried:
                    video.status = VideoStatus.AI_MODERATING
                    retried_video_ids.add(video.id)

            if moderation_ids_to_clear:
                await self.db.execute(
                    delete(AIModerationEvidence).where(
                        AIModerationEvidence.ai_moderation_id.in_(
                            moderation_ids_to_clear
                        )
                    )
                )
            if outbox_items:
                created_events = await self.outbox_repo.create_many(outbox_items)
                for target_job, created_event in zip(
                    retried_jobs_for_events,
                    created_events,
                    strict=True,
                ):
                    target_job.active_outbox_event_id = created_event.id
            if audit_items:
                await self.audit_repo.create_many(audit_items)

            await self.db.commit()
            return retried_job_ids, len(retried_video_ids)
        except Exception:
            await self.db.rollback()
            raise

    async def list_workers(
        self,
        worker_type: WorkerType | None = None,
        status: WorkerStatus | None = None,
    ) -> dict[str, object]:
        now = datetime.now(timezone.utc)
        interval_seconds = settings.worker_heartbeat_interval_seconds
        timeout_seconds = settings.worker_heartbeat_timeout_seconds
        nodes = await self.worker_node_repo.list_all()

        counts_by_type: dict[WorkerType, dict[str, int]] = {
            item: {
                "online_count": 0,
                "busy_count": 0,
                "idle_count": 0,
                "offline_count": 0,
            }
            for item in WorkerType
        }
        items: list[dict[str, object]] = []
        total_online = 0
        busy_count = 0
        idle_count = 0
        offline_count = 0

        for node in nodes:
            effective_status, is_online, started_at, last_hb = (
                resolve_worker_node_online_state(
                    node=node,
                    now=now,
                    timeout_seconds=timeout_seconds,
                )
            )
            active_jobs_count = node.active_jobs_count if is_online else 0
            current_job_id = node.current_job_id if is_online else None

            bucket = counts_by_type[node.worker_type]
            if is_online:
                bucket["online_count"] += 1
                total_online += 1
                if effective_status == WorkerStatus.BUSY:
                    bucket["busy_count"] += 1
                    busy_count += 1
                else:
                    bucket["idle_count"] += 1
                    idle_count += 1
            else:
                bucket["offline_count"] += 1
                offline_count += 1

            if worker_type is not None and node.worker_type != worker_type:
                continue
            if status is not None and effective_status != status:
                continue

            items.append(
                {
                    "id": node.id,
                    "instance_id": node.instance_id,
                    "worker_type": node.worker_type,
                    "hostname": node.hostname,
                    "pid": node.pid,
                    "queue_name": node.queue_name,
                    "status": effective_status,
                    "is_online": is_online,
                    "active_jobs_count": active_jobs_count,
                    "max_jobs": node.max_jobs,
                    "processed_jobs_count": node.processed_jobs_count,
                    "current_job_id": current_job_id,
                    "started_at": started_at,
                    "last_heartbeat_at": last_hb,
                }
            )

        by_type = [{"worker_type": item, **counts_by_type[item]} for item in WorkerType]
        return {
            "heartbeat_interval_seconds": interval_seconds,
            "heartbeat_timeout_seconds": timeout_seconds,
            "total_online": total_online,
            "busy_count": busy_count,
            "idle_count": idle_count,
            "offline_count": offline_count,
            "by_type": by_type,
            "items": items,
        }

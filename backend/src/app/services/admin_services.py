from dataclasses import asdict
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.constants import VIDEO_PROCESSING_TASK
from app.core.enums import (
    AIModerationStatus,
    AppealStatus,
    AuditAction,
    AuditTargetType,
    JobName,
    JobStatus,
    NotificationCategory,
    NotificationType,
    OutboxEventStatus,
    ReportStatus,
    UserRole,
    VideoStatus,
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
from app.models.outbox_event import OutboxEvent
from app.models.user import User
from app.models.user_follow import UserFollow
from app.models.user_moderation_action import UserModerationAction
from app.models.video import Video
from app.models.video_appeal import VideoAppeal
from app.models.video_bookmark import VideoBookmark
from app.models.video_comment import VideoComment
from app.models.video_comment_report import VideoCommentReport
from app.models.video_job import VideoJob
from app.models.video_like import VideoLike
from app.models.video_report import VideoReport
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
            "total_users": await self.user_repo.count(
                [User.deleted_at.is_(None)]
            ),
            "active_users": await self.user_repo.count(
                [
                    User.deleted_at.is_(None),
                    User.is_active.is_(True),
                ]
            ),
            "total_videos": await self.video_repo.count(
                [Video.deleted_at.is_(None)]
            ),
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
                asdict(stats)
                for stats in await self.audit_repo.get_moderator_stats()
            ],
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
            count_rows(Video, Video.owner_id == user_id, Video.deleted_at.is_not(None))
            .label("deleted_videos"),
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
                update_data.get("role", UserRole.SUPER_ADMIN)
                != UserRole.SUPER_ADMIN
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
                if (
                    moderation is None
                    or moderation.status != AIModerationStatus.FAILED
                ):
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

                    await self.outbox_repo.expire_if_active(
                        job.active_outbox_event_id
                    )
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

        by_type = [
            {"worker_type": item, **counts_by_type[item]}
            for item in WorkerType
        ]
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

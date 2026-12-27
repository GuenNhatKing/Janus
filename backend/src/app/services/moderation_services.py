from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    EMAIL_MODERATION_ACTION_TASK,
    VIDEO_EMBEDDING_SYNC_TASK,
)
from app.core.enums import (
    AppealStatus,
    AuditAction,
    AuditTargetType,
    ModerationStatus,
    NotificationCategory,
    NotificationType,
    OutboxEventStatus,
    ReportStatus,
    UserModerationActionType,
    UserRole,
    VideoStatus,
    VideoViolationType,
    VideoVisibility,
)
from app.core.exceptions import (
    InvalidModerationReviewException,
    InvalidUserModerationActionException,
    ModerationClaimConflictException,
    ModerationClaimNotFoundException,
    ModerationClaimPermissionException,
    ModerationVideoAlreadyReviewedException,
    ModeratorCannotModerateOwnContentException,
    ModeratorCannotReviewOwnRejectionException,
    PermissionDeniedException,
    UserNotFoundException,
    VideoAppealAlreadyDecidedException,
    VideoAppealNotFoundException,
    VideoCommentNotFoundException,
    VideoNotFoundException,
    VideoNotPendingReviewException,
    VideoReportAlreadyProcessedException,
    VideoReportNotFoundException,
)
from app.core.messages import ModerationMessage, UserEnforcementMessage
from app.models.ai_moderation import AIModeration
from app.models.moderation_review import ModerationReview
from app.models.user import User
from app.models.user_moderation_action import UserModerationAction
from app.models.video import Video
from app.models.video_appeal import VideoAppeal
from app.models.video_comment import VideoComment
from app.models.video_report import VideoReport
from app.repositories.ai_moderation import AIModerationRepository
from app.repositories.audit_log import AuditLogRepository
from app.repositories.base import Page
from app.repositories.moderation_review import ModerationReviewRepository
from app.repositories.outbox_event import OutboxEventRepository
from app.repositories.user import UserRepository
from app.repositories.user_moderation_action import UserModerationActionRepository
from app.repositories.video import VideoRepository
from app.repositories.video_appeal import VideoAppealRepository
from app.repositories.video_comment import VideoCommentRepository
from app.repositories.video_comment_report import VideoCommentReportRepository
from app.repositories.video_label import VideoLabelRepository
from app.repositories.video_report import (
    GroupedVideoReportsPage,
    VideoReportRepository,
)
from app.schemas.moderation import (
    ModerationAppealUpdateRequest,
    ModerationReportUpdateRequest,
    ModerationReviewCreateRequest,
    UserModerationSuspensionCreateRequest,
    UserModerationWarningCreateRequest,
)
from app.services.avatar_services import (
    get_avatar_download_urls as get_signed_avatar_download_urls,
)
from app.services.notification_services import NotificationService
from app.services.redis_services import RedisService
from app.services.storage_services import StorageService
from app.services.video_tracking_services import VideoFeedIndexService


class ModerationService:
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
        self.video_repo = VideoRepository(db)
        self.video_label_repo = VideoLabelRepository(db)
        self.ai_moderation_repo = AIModerationRepository(db)
        self.review_repo = ModerationReviewRepository(db)
        self.comment_repo = VideoCommentRepository(db)
        self.comment_report_repo = VideoCommentReportRepository(db)
        self.report_repo = VideoReportRepository(db)
        self.appeal_repo = VideoAppealRepository(db)
        self.user_repo = UserRepository(db)
        self.user_action_repo = UserModerationActionRepository(db)
        self.outbox_repo = OutboxEventRepository(db)
        self.audit_repo = AuditLogRepository(db)
        self.notification_service = NotificationService(
            db,
            storage_service=storage_service,
            redis_service=redis_service,
        )

    async def get_avatar_download_urls(
        self,
        avatar_urls: list[str | None],
    ) -> list[str | None]:
        return await get_signed_avatar_download_urls(
            storage_service=self.storage_service,
            avatar_urls=avatar_urls,
        )

    async def _sync_feed_index(self, video_id: UUID) -> None:
        if self.feed_index_service is None:
            return
        video = await self.video_repo.get_by_id(video_id)
        if video is None:
            return
        labels = await self.video_label_repo.get_labels_by_video_id(video.id)
        await self.feed_index_service.sync_video(video, labels)

    async def list_videos(
        self,
        page: int,
        page_size: int,
        search: str | None,
        is_claimed: bool | None,
        owner_id: UUID | None,
        visibility: VideoVisibility | None,
    ) -> Page[Video]:
        return await self.video_repo.get_moderation_queue(
            page=page,
            page_size=page_size,
            search=search,
            is_claimed=is_claimed,
            owner_id=owner_id,
            visibility=visibility,
        )

    async def list_comments(
        self,
        page: int,
        page_size: int,
        search: str | None,
        report_status: ReportStatus,
        violation_type: VideoViolationType | None,
        video_id: UUID | None,
        author_id: UUID | None,
    ) -> Page[VideoComment]:
        return await self.comment_repo.get_reported_comments(
            page=page,
            page_size=page_size,
            search=search,
            report_status=report_status,
            violation_type=violation_type,
            video_id=video_id,
            author_id=author_id,
        )

    async def delete_comment(self, comment_id: UUID, moderator: User) -> None:
        comment = await self.comment_repo.get_by_id(comment_id)
        if comment is None or comment.deleted_at is not None:
            raise VideoCommentNotFoundException()

        video = await self.video_repo.get_by_id_for_update(comment.video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()

        comment = await self.comment_repo.get_by_id_for_update(comment_id)
        if comment is None or comment.deleted_at is not None:
            raise VideoCommentNotFoundException()
        if comment.author_id == moderator.id:
            raise ModeratorCannotModerateOwnContentException()

        try:
            deleted_at = datetime.now(timezone.utc)
            deleted_count = 1
            comment_ids = [comment.id]

            if comment.parent_id is None:
                replies = await self.comment_repo.get_active_replies_for_update(
                    comment.id
                )
                for reply in replies:
                    reply.deleted_at = deleted_at
                    comment_ids.append(reply.id)
                deleted_count += len(replies)
                comment.reply_count = 0
            else:
                parent = await self.comment_repo.get_by_id_for_update(
                    comment.parent_id
                )
                if parent is not None and parent.deleted_at is None:
                    parent.reply_count = max(0, parent.reply_count - 1)

            comment_author_id = comment.author_id
            comment_preview = comment.content[:80]
            await self.user_action_repo.create(
                {
                    "user_id": comment_author_id,
                    "moderator_id": moderator.id,
                    "action_type": UserModerationActionType.COMMENT_REMOVED,
                    "reason": UserEnforcementMessage.COMMENT_REMOVED_REASON.value,
                    "comment_id": comment.id,
                }
            )
            await self.notification_service.create_notification(
                recipient_id=comment_author_id,
                category=NotificationCategory.MODERATION_AND_VIOLATION,
                notification_type=NotificationType.COMMENT_REMOVED,
                title="Bình luận của bạn đã bị ẩn",
                message=(
                    "Một bình luận của bạn đã bị kiểm duyệt viên ẩn do "
                    f"vi phạm quy định: {UserEnforcementMessage.COMMENT_REMOVED_REASON.value}"
                ),
                video_id=video.id,
                comment_id=comment.id,
                payload={
                    "comment_preview": comment_preview,
                    "reason": UserEnforcementMessage.COMMENT_REMOVED_REASON.value,
                },
            )
            comment.deleted_at = deleted_at
            video.comment_count = max(0, video.comment_count - deleted_count)
            await self.comment_report_repo.resolve_open_reports(comment_ids)
            await self.audit_repo.create(
                {
                    "actor_id": moderator.id,
                    "actor_role": moderator.role,
                    "actor_username": moderator.username,
                    "action": AuditAction.COMMENT_REMOVED,
                    "target_type": AuditTargetType.VIDEO_COMMENT,
                    "target_id": comment.id,
                    "details": {"video_id": str(video.id)},
                }
            )
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        await self.notification_service.sync_user_cache(comment_author_id)

    async def list_reports(
        self,
        page: int,
        page_size: int,
        report_status: ReportStatus,
        violation_type: VideoViolationType | None,
        video_id: UUID | None,
        reporter_id: UUID | None,
    ) -> Page[VideoReport]:
        return await self.report_repo.get_moderation_reports(
            page=page,
            page_size=page_size,
            report_status=report_status,
            violation_type=violation_type,
            video_id=video_id,
            reporter_id=reporter_id,
        )

    async def list_grouped_reports(
        self,
        page: int,
        page_size: int,
        report_status: ReportStatus,
        violation_type: VideoViolationType | None,
    ) -> GroupedVideoReportsPage:
        return await self.report_repo.get_grouped_moderation_reports(
            page=page,
            page_size=page_size,
            report_status=report_status,
            violation_type=violation_type,
        )

    async def get_report(self, report_id: UUID) -> VideoReport:
        report = await self.report_repo.get_for_moderation(report_id)
        if report is None:
            raise VideoReportNotFoundException()
        return report

    async def _reject_reported_video_if_needed(
        self,
        video: Video,
        moderator: User,
    ) -> bool:
        if video.status == VideoStatus.REJECTED:
            return False

        reason = UserEnforcementMessage.VIDEO_REPORT_REJECTED_REASON.value
        video.status = VideoStatus.REJECTED
        video.claimed_by_id = None
        video.claimed_at = None
        await self.review_repo.create(
            {
                "video_id": video.id,
                "moderator_id": moderator.id,
                "status": ModerationStatus.REJECT,
                "reject_reason": reason,
            }
        )
        await self.user_action_repo.create(
            {
                "user_id": video.owner_id,
                "moderator_id": moderator.id,
                "action_type": UserModerationActionType.VIDEO_REJECTED,
                "reason": reason,
                "video_id": video.id,
            }
        )
        await self.audit_repo.create(
            {
                "actor_id": moderator.id,
                "actor_role": moderator.role,
                "actor_username": moderator.username,
                "action": AuditAction.VIDEO_REJECTED,
                "target_type": AuditTargetType.VIDEO,
                "target_id": video.id,
                "details": {"source": "VIDEO_REPORT"},
            }
        )
        await self.outbox_repo.create(
            {
                "task_name": VIDEO_EMBEDDING_SYNC_TASK,
                "payload": {"video_id": str(video.id)},
                "status": OutboxEventStatus.PENDING,
            }
        )
        await self.notification_service.create_video_status_notification(
            recipient_id=video.owner_id,
            video_id=video.id,
            notification_type=NotificationType.VIDEO_REJECTED,
            video_caption=video.caption,
            reason=reason,
        )
        return True

    async def update_report_status(
        self,
        report_id: UUID,
        moderator: User,
        payload: ModerationReportUpdateRequest,
    ) -> VideoReport:
        report = await self.report_repo.get_by_id_for_update(report_id)
        if report is None:
            raise VideoReportNotFoundException()
        if report.status != ReportStatus.OPEN:
            raise VideoReportAlreadyProcessedException()

        video_id = report.video_id
        video = await self.video_repo.get_by_id_for_update(video_id)
        if video is not None and video.owner_id == moderator.id:
            raise ModeratorCannotModerateOwnContentException()

        is_resolved = payload.status.value == ReportStatus.RESOLVED.value
        video_rejected = False
        rejected_owner_id: UUID | None = None

        try:
            report.status = ReportStatus(payload.status.value)
            await self.audit_repo.create(
                {
                    "actor_id": moderator.id,
                    "actor_role": moderator.role,
                    "actor_username": moderator.username,
                    "action": (
                        AuditAction.VIDEO_REPORT_RESOLVED
                        if is_resolved
                        else AuditAction.VIDEO_REPORT_DISMISSED
                    ),
                    "target_type": AuditTargetType.VIDEO_REPORT,
                    "target_id": report.id,
                    "details": {"status": payload.status.value},
                }
            )
            if is_resolved:
                if video is not None and video.deleted_at is None:
                    video_rejected = await self._reject_reported_video_if_needed(
                        video=video,
                        moderator=moderator,
                    )
                    if video_rejected:
                        rejected_owner_id = video.owner_id
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        if video_rejected:
            if rejected_owner_id is not None:
                await self.notification_service.sync_user_cache(rejected_owner_id)
            await self._sync_feed_index(video_id)

        return await self.get_report(report_id)

    async def update_video_reports_status(
        self,
        video_id: UUID,
        moderator: User,
        payload: ModerationReportUpdateRequest,
    ) -> tuple[int, VideoStatus]:
        video = await self.video_repo.get_by_id_for_update(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()
        if video.owner_id == moderator.id:
            raise ModeratorCannotModerateOwnContentException()

        reports = await self.report_repo.get_open_by_video_id_for_update(video_id)
        if not reports:
            raise VideoReportAlreadyProcessedException()

        is_resolved = payload.status.value == ReportStatus.RESOLVED.value
        target_status = ReportStatus(payload.status.value)
        video_rejected = False

        try:
            for report in reports:
                report.status = target_status
                await self.audit_repo.create(
                    {
                        "actor_id": moderator.id,
                        "actor_role": moderator.role,
                        "actor_username": moderator.username,
                        "action": (
                            AuditAction.VIDEO_REPORT_RESOLVED
                            if is_resolved
                            else AuditAction.VIDEO_REPORT_DISMISSED
                        ),
                        "target_type": AuditTargetType.VIDEO_REPORT,
                        "target_id": report.id,
                        "details": {
                            "status": payload.status.value,
                            "video_id": str(video_id),
                            "bulk": True,
                        },
                    }
                )
            if is_resolved:
                video_rejected = await self._reject_reported_video_if_needed(
                    video=video,
                    moderator=moderator,
                )
            final_video_status = video.status
            rejected_owner_id = video.owner_id if video_rejected else None
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        if video_rejected:
            if rejected_owner_id is not None:
                await self.notification_service.sync_user_cache(rejected_owner_id)
            await self._sync_feed_index(video_id)

        return len(reports), final_video_status

    async def list_appeals(
        self,
        page: int,
        page_size: int,
        appeal_status: AppealStatus,
        video_id: UUID | None,
        appellant_id: UUID | None,
        moderator_id: UUID | None,
    ) -> Page[VideoAppeal]:
        return await self.appeal_repo.get_moderation_appeals(
            page=page,
            page_size=page_size,
            appeal_status=appeal_status,
            video_id=video_id,
            appellant_id=appellant_id,
            moderator_id=moderator_id,
        )

    async def get_appeal(self, appeal_id: UUID) -> VideoAppeal:
        appeal = await self.appeal_repo.get_for_moderation(appeal_id)
        if appeal is None:
            raise VideoAppealNotFoundException()
        return appeal

    async def update_appeal(
        self,
        appeal_id: UUID,
        moderator: User,
        payload: ModerationAppealUpdateRequest,
    ) -> VideoAppeal:
        appeal = await self.appeal_repo.get_by_id_for_update(appeal_id)
        if appeal is None:
            raise VideoAppealNotFoundException()
        appeal_video_id = appeal.video_id
        if appeal.status != AppealStatus.OPEN:
            raise VideoAppealAlreadyDecidedException()

        video = await self.video_repo.get_by_id_for_update(appeal.video_id)
        if appeal.appellant_id == moderator.id or (
            video is not None and video.owner_id == moderator.id
        ):
            raise ModeratorCannotModerateOwnContentException()

        has_rejected_video = await self.review_repo.exists(
            [
                ModerationReview.video_id == appeal.video_id,
                ModerationReview.moderator_id == moderator.id,
                ModerationReview.status == ModerationStatus.REJECT,
            ]
        )
        if has_rejected_video:
            raise ModeratorCannotReviewOwnRejectionException()

        is_approved = payload.status.value == AppealStatus.APPROVED.value
        if is_approved and (video is None or video.deleted_at is not None):
            raise VideoNotFoundException()

        appellant_id = appeal.appellant_id
        appeal_payload: dict[str, str] = {}
        if payload.decision_reason:
            appeal_payload["reason"] = payload.decision_reason
        if is_approved and video is not None and video.caption:
            appeal_payload["video_caption"] = video.caption[:120]

        try:
            now = datetime.now(timezone.utc)
            appeal.status = AppealStatus(payload.status)
            appeal.moderator_id = moderator.id
            appeal.decision_reason = payload.decision_reason
            appeal.decided_at = now
            if is_approved and video is not None:
                video.status = VideoStatus.PUBLISHED
                if video.published_at is None:
                    video.published_at = now
                await self.outbox_repo.create(
                    {
                        "task_name": VIDEO_EMBEDDING_SYNC_TASK,
                        "payload": {"video_id": str(video.id)},
                        "status": OutboxEventStatus.PENDING,
                    }
                )

            await self.notification_service.create_notification(
                recipient_id=appellant_id,
                category=NotificationCategory.APPEAL,
                notification_type=(
                    NotificationType.APPEAL_APPROVED
                    if is_approved
                    else NotificationType.APPEAL_REJECTED
                ),
                title=(
                    "Khiếu nại video được chấp thuận"
                    if is_approved
                    else "Khiếu nại video bị từ chối"
                ),
                message=(
                    "Khiếu nại của bạn đã được chấp thuận và video đã được xuất bản trở lại."
                    if is_approved
                    else "Khiếu nại của bạn đã bị từ chối."
                )
                + (
                    f" Lý do: {payload.decision_reason}"
                    if payload.decision_reason
                    else ""
                ),
                video_id=appeal_video_id,
                appeal_id=appeal.id,
                payload=appeal_payload or None,
            )

            await self.audit_repo.create(
                {
                    "actor_id": moderator.id,
                    "actor_role": moderator.role,
                    "actor_username": moderator.username,
                    "action": (
                        AuditAction.APPEAL_APPROVED
                        if is_approved
                        else AuditAction.APPEAL_REJECTED
                    ),
                    "target_type": AuditTargetType.VIDEO_APPEAL,
                    "target_id": appeal.id,
                    "details": {"status": payload.status.value},
                }
            )
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        await self.notification_service.sync_user_cache(appellant_id)
        if is_approved:
            await self._sync_feed_index(appeal_video_id)

        return await self.get_appeal(appeal_id)

    async def get_video(self, video_id: UUID) -> Video:
        video = await self.video_repo.get_for_moderation(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()
        return video

    async def claim_video(self, video_id: UUID, moderator: User) -> Video:
        video = await self.video_repo.get_by_id_for_update(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()
        if video.status != VideoStatus.PENDING_REVIEW:
            raise VideoNotPendingReviewException()
        if video.owner_id == moderator.id:
            raise ModeratorCannotModerateOwnContentException()
        if await self.review_repo.exists([ModerationReview.video_id == video.id]):
            raise ModerationVideoAlreadyReviewedException()

        if video.claimed_by_id is not None:
            if video.claimed_by_id == moderator.id:
                return await self.get_video(video_id)
            raise ModerationClaimConflictException()

        try:
            video.claimed_by_id = moderator.id
            video.claimed_at = datetime.now(timezone.utc)
            await self.audit_repo.create(
                {
                    "actor_id": moderator.id,
                    "actor_role": moderator.role,
                    "actor_username": moderator.username,
                    "action": AuditAction.VIDEO_CLAIMED,
                    "target_type": AuditTargetType.VIDEO,
                    "target_id": video.id,
                }
            )
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        return await self.get_video(video_id)

    async def release_video(self, video_id: UUID, moderator: User) -> Video:
        video = await self.video_repo.get_by_id_for_update(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()
        if video.status != VideoStatus.PENDING_REVIEW:
            raise VideoNotPendingReviewException()
        if video.claimed_by_id is None:
            raise ModerationClaimNotFoundException()
        if video.claimed_by_id != moderator.id:
            raise ModerationClaimPermissionException()

        try:
            video.claimed_by_id = None
            video.claimed_at = None
            await self.audit_repo.create(
                {
                    "actor_id": moderator.id,
                    "actor_role": moderator.role,
                    "actor_username": moderator.username,
                    "action": AuditAction.VIDEO_RELEASED,
                    "target_type": AuditTargetType.VIDEO,
                    "target_id": video.id,
                }
            )
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        return await self.get_video(video_id)

    async def create_review(
        self,
        video_id: UUID,
        moderator: User,
        payload: ModerationReviewCreateRequest,
    ) -> ModerationReview:
        if (
            payload.status == ModerationStatus.REJECT
            and payload.reject_reason is None
        ):
            raise InvalidModerationReviewException(
                ModerationMessage.REJECT_REASON_REQUIRED.value
            )
        if (
            payload.status == ModerationStatus.APPROVE
            and payload.reject_reason is not None
        ):
            raise InvalidModerationReviewException(
                ModerationMessage.REJECT_REASON_NOT_ALLOWED.value
            )

        video = await self.video_repo.get_by_id_for_update(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()
        if video.status != VideoStatus.PENDING_REVIEW:
            raise VideoNotPendingReviewException()
        if video.owner_id == moderator.id:
            raise ModeratorCannotModerateOwnContentException()
        if video.claimed_by_id is None:
            raise ModerationClaimNotFoundException()
        if video.claimed_by_id != moderator.id:
            raise ModerationClaimPermissionException()
        if await self.review_repo.exists([ModerationReview.video_id == video.id]):
            raise ModerationVideoAlreadyReviewedException()

        try:
            review = await self.review_repo.create(
                {
                    "video_id": video.id,
                    "moderator_id": moderator.id,
                    "status": payload.status,
                    "reject_reason": payload.reject_reason,
                }
            )
            review_id = review.id
            owner_id = video.owner_id
            if payload.status == ModerationStatus.APPROVE:
                video.status = VideoStatus.PUBLISHED
                if video.published_at is None:
                    video.published_at = datetime.now(timezone.utc)
                await self.outbox_repo.create(
                    {
                        "task_name": VIDEO_EMBEDDING_SYNC_TASK,
                        "payload": {"video_id": str(video.id)},
                        "status": OutboxEventStatus.PENDING,
                    }
                )
                await self.notification_service.create_video_status_notification(
                    recipient_id=owner_id,
                    video_id=video.id,
                    notification_type=NotificationType.VIDEO_PUBLISHED,
                    video_caption=video.caption,
                )
            else:
                video.status = VideoStatus.REJECTED
                await self.user_action_repo.create(
                    {
                        "user_id": owner_id,
                        "moderator_id": moderator.id,
                        "action_type": UserModerationActionType.VIDEO_REJECTED,
                        "reason": payload.reject_reason,
                        "video_id": video.id,
                    }
                )
                await self.notification_service.create_video_status_notification(
                    recipient_id=owner_id,
                    video_id=video.id,
                    notification_type=NotificationType.VIDEO_REJECTED,
                    video_caption=video.caption,
                    reason=payload.reject_reason,
                )
            video.claimed_by_id = None
            video.claimed_at = None
            await self.audit_repo.create(
                {
                    "actor_id": moderator.id,
                    "actor_role": moderator.role,
                    "actor_username": moderator.username,
                    "action": (
                        AuditAction.VIDEO_APPROVED
                        if payload.status == ModerationStatus.APPROVE
                        else AuditAction.VIDEO_REJECTED
                    ),
                    "target_type": AuditTargetType.VIDEO,
                    "target_id": video.id,
                    "details": {"status": payload.status.value},
                }
            )
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        await self.notification_service.sync_user_cache(owner_id)
        if payload.status == ModerationStatus.APPROVE:
            await self._sync_feed_index(video_id)

        result = await self.review_repo.get_with_moderator(review_id)
        if result is None:
            raise VideoNotFoundException()
        return result

    async def get_review_history(
        self,
        video_id: UUID,
        page: int,
        page_size: int,
    ) -> Page[ModerationReview]:
        await self.get_video(video_id)
        return await self.review_repo.get_video_reviews(
            video_id=video_id,
            page=page,
            page_size=page_size,
        )

    async def get_ai_moderations(
        self,
        video_id: UUID,
    ) -> list[AIModeration]:
        await self.get_video(video_id)
        return await self.ai_moderation_repo.get_by_video_with_evidences(video_id)


    async def _get_enforcement_target(
        self,
        user_id: UUID,
        for_update: bool = False,
    ) -> User:
        user = (
            await self.user_repo.get_by_id_for_update(user_id)
            if for_update
            else await self.user_repo.get_by_id(user_id)
        )
        if user is None or user.deleted_at is not None:
            raise UserNotFoundException()
        if user.role != UserRole.USER:
            raise PermissionDeniedException()
        return user

    async def _validate_user_action_context(
        self,
        user_id: UUID,
        video_id: UUID | None,
        comment_id: UUID | None,
    ) -> None:
        if video_id is not None and comment_id is not None:
            raise InvalidUserModerationActionException(
                UserEnforcementMessage.ONLY_ONE_CONTEXT.value
            )
        if video_id is not None:
            video = await self.video_repo.get_by_id(video_id)
            if video is None or video.owner_id != user_id:
                raise InvalidUserModerationActionException(
                    UserEnforcementMessage.INVALID_CONTEXT.value
                )
        if comment_id is not None:
            comment = await self.comment_repo.get_by_id(comment_id)
            if comment is None or comment.author_id != user_id:
                raise InvalidUserModerationActionException(
                    UserEnforcementMessage.INVALID_CONTEXT.value
                )

    async def _create_user_action_and_email(
        self,
        user: User,
        moderator: User,
        action_type: UserModerationActionType,
        reason: str,
        video_id: UUID | None = None,
        comment_id: UUID | None = None,
        expires_at: datetime | None = None,
    ) -> UserModerationAction:
        action = await self.user_action_repo.create(
            {
                "user_id": user.id,
                "moderator_id": moderator.id,
                "action_type": action_type,
                "reason": reason,
                "video_id": video_id,
                "comment_id": comment_id,
                "expires_at": expires_at,
            }
        )
        await self.outbox_repo.create(
            {
                "task_name": EMAIL_MODERATION_ACTION_TASK,
                "payload": {
                    "user_id": str(user.id),
                    "recipient": user.email,
                    "display_name": user.display_name,
                    "action_type": action_type.value,
                    "reason": reason,
                    "expires_at": expires_at.isoformat() if expires_at else None,
                },
                "status": OutboxEventStatus.PENDING,
            }
        )
        if action_type == UserModerationActionType.WARNING:
            await self.notification_service.create_notification(
                recipient_id=user.id,
                category=NotificationCategory.MODERATION_AND_VIOLATION,
                notification_type=NotificationType.USER_WARNED,
                title="Bạn đã nhận một cảnh cáo vi phạm",
                message=f"Tài khoản của bạn bị cảnh cáo với lý do: {reason}",
                video_id=video_id,
                comment_id=comment_id,
                payload={"reason": reason},
            )
        elif action_type == UserModerationActionType.SUSPENSION:
            expiration_label = (
                expires_at.astimezone(timezone.utc).strftime("%d/%m/%Y %H:%M UTC")
                if expires_at is not None
                else ""
            )
            notif_payload: dict[str, str] = {"reason": reason}
            if expires_at is not None:
                notif_payload["expires_at"] = expires_at.isoformat()
            await self.notification_service.create_notification(
                recipient_id=user.id,
                category=NotificationCategory.MODERATION_AND_VIOLATION,
                notification_type=NotificationType.USER_SUSPENDED,
                title="Tài khoản bị tạm đình chỉ",
                message=(
                    f"Bạn bị tạm đình chỉ quyền đăng video và bình luận "
                    f"đến {expiration_label}. Lý do: {reason}"
                ),
                video_id=video_id,
                comment_id=comment_id,
                payload=notif_payload,
            )
        return action

    async def get_user_moderation_history(
        self,
        user_id: UUID,
        page: int,
        page_size: int,
    ) -> tuple[User, Page[UserModerationAction]]:
        user = await self._get_enforcement_target(user_id)
        actions = await self.user_action_repo.get_user_history(
            user_id=user_id,
            page=page,
            page_size=page_size,
        )
        return user, actions

    async def create_user_warning(
        self,
        user_id: UUID,
        moderator: User,
        payload: UserModerationWarningCreateRequest,
    ) -> UserModerationAction:
        try:
            user = await self._get_enforcement_target(user_id, for_update=True)
            await self._validate_user_action_context(
                user.id,
                payload.video_id,
                payload.comment_id,
            )
            action = await self._create_user_action_and_email(
                user=user,
                moderator=moderator,
                action_type=UserModerationActionType.WARNING,
                reason=payload.reason,
                video_id=payload.video_id,
                comment_id=payload.comment_id,
            )
            await self.audit_repo.create(
                {
                    "actor_id": moderator.id,
                    "actor_role": moderator.role,
                    "actor_username": moderator.username,
                    "action": AuditAction.USER_WARNED,
                    "target_type": AuditTargetType.USER,
                    "target_id": user.id,
                    "details": {
                        "reason": payload.reason,
                        "video_id": str(payload.video_id) if payload.video_id else None,
                        "comment_id": (
                            str(payload.comment_id) if payload.comment_id else None
                        ),
                    },
                }
            )
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise
        await self.notification_service.sync_user_cache(user_id)
        result = await self.user_action_repo.get_by_id_with_moderator(action.id)
        if result is None:
            raise UserNotFoundException()
        return result

    async def suspend_user(
        self,
        user_id: UUID,
        moderator: User,
        payload: UserModerationSuspensionCreateRequest,
    ) -> UserModerationAction:
        try:
            user = await self._get_enforcement_target(user_id, for_update=True)
            await self._validate_user_action_context(
                user.id,
                payload.video_id,
                payload.comment_id,
            )
            now = datetime.now(timezone.utc)
            current_expiration = (
                await self.user_action_repo.get_active_suspension_expires_at(
                    user_id=user.id,
                    now=now,
                )
            )
            if current_expiration is not None and current_expiration.tzinfo is None:
                current_expiration = current_expiration.replace(tzinfo=timezone.utc)
            expires_at = max(now, current_expiration or now) + timedelta(
                days=payload.duration_days
            )
            action = await self._create_user_action_and_email(
                user=user,
                moderator=moderator,
                action_type=UserModerationActionType.SUSPENSION,
                reason=payload.reason,
                video_id=payload.video_id,
                comment_id=payload.comment_id,
                expires_at=expires_at,
            )
            await self.audit_repo.create(
                {
                    "actor_id": moderator.id,
                    "actor_role": moderator.role,
                    "actor_username": moderator.username,
                    "action": AuditAction.USER_SUSPENDED,
                    "target_type": AuditTargetType.USER,
                    "target_id": user.id,
                    "details": {
                        "reason": payload.reason,
                        "duration_days": int(payload.duration_days),
                        "expires_at": expires_at.isoformat(),
                        "video_id": str(payload.video_id) if payload.video_id else None,
                        "comment_id": (
                            str(payload.comment_id) if payload.comment_id else None
                        ),
                    },
                }
            )
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise
        await self.notification_service.sync_user_cache(user_id)
        result = await self.user_action_repo.get_by_id_with_moderator(action.id)
        if result is None:
            raise UserNotFoundException()
        return result

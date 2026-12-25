from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.nsfw.constants import NSFW_IMAGE_MODERATION_TASK
from app.core.enums import (
    AIModerationStatus,
    ImageModerationTargetType,
    NotificationType,
    OutboxEventStatus,
)
from app.core.exceptions import InvalidImageError, StorageError
from app.repositories.outbox_event import OutboxEventRepository
from app.repositories.user import UserRepository
from app.repositories.video import VideoRepository
from app.services.notification_services import NotificationService
from app.services.storage_services import StorageService

if TYPE_CHECKING:
    from app.ai.nsfw.main import NSFWVideoModerator

logger = logging.getLogger(__name__)

TERMINAL_OUTBOX_STATUSES = {
    OutboxEventStatus.COMPLETED,
    OutboxEventStatus.FAILED,
    OutboxEventStatus.EXPIRED,
}


class ImageModerationService:
    def __init__(
        self,
        db: AsyncSession,
        storage_service: StorageService,
    ) -> None:
        self.db = db
        self.storage_service = storage_service
        self.video_repo = VideoRepository(db)
        self.user_repo = UserRepository(db)
        self.outbox_repo = OutboxEventRepository(db)
        self.notification_service = NotificationService(db)

    async def _cleanup_file(self, key: str | None) -> None:
        if not key:
            return
        try:
            await self.storage_service.delete_file(key)
        except StorageError:
            logger.warning("Không thể xóa file tạm ảnh: %s", key, exc_info=True)

    async def _complete_event(self, outbox_event_id: UUID) -> None:
        event = await self.outbox_repo.get_by_id_for_update(outbox_event_id)
        if event is not None:
            event.status = OutboxEventStatus.COMPLETED
            event.payload = None

    async def is_current_pending(
        self,
        target_type: ImageModerationTargetType,
        target_id: UUID,
        staging_path: str,
        outbox_event_id: UUID,
    ) -> bool:
        event = await self.outbox_repo.get_by_id(outbox_event_id)
        if event is None or event.status in TERMINAL_OUTBOX_STATUSES:
            return False
        if event.task_name != NSFW_IMAGE_MODERATION_TASK:
            return False

        if target_type == ImageModerationTargetType.VIDEO_THUMBNAIL:
            video = await self.video_repo.get_by_id(target_id)
            return (
                video is not None
                and video.deleted_at is None
                and video.pending_thumbnail_path == staging_path
            )

        user = await self.user_repo.get_by_id(target_id)
        return (
            user is not None
            and user.deleted_at is None
            and user.is_active
            and user.pending_avatar_path == staging_path
        )

    async def complete_stale_event(
        self,
        staging_path: str,
        outbox_event_id: UUID,
    ) -> None:
        try:
            await self._complete_event(outbox_event_id)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise
        await self._cleanup_file(staging_path)

    async def process_image_moderation(
        self,
        *,
        target_type: ImageModerationTargetType,
        target_id: UUID,
        staging_path: str,
        extension: str,
        outbox_event_id: UUID,
        image_path: str,
        moderator: NSFWVideoModerator,
    ) -> None:
        is_rejected = False
        reject_reason: str | None = None
        try:
            result = await asyncio.to_thread(moderator.moderate_image, image_path)
            if result.status == AIModerationStatus.BLOCK:
                is_rejected = True
                reject_reason = (
                    "Ảnh chứa nội dung không phù hợp với tiêu chuẩn cộng đồng."
                )
        except InvalidImageError as exc:
            is_rejected = True
            reject_reason = exc.message

        if is_rejected:
            await self._reject_pending_image(
                target_type=target_type,
                target_id=target_id,
                staging_path=staging_path,
                outbox_event_id=outbox_event_id,
                reason=reject_reason,
            )
            return

        await self._approve_pending_image(
            target_type=target_type,
            target_id=target_id,
            staging_path=staging_path,
            extension=extension,
            outbox_event_id=outbox_event_id,
        )

    async def _approve_pending_image(
        self,
        *,
        target_type: ImageModerationTargetType,
        target_id: UUID,
        staging_path: str,
        extension: str,
        outbox_event_id: UUID,
    ) -> None:
        destination_path: str
        previous_path: str | None = None
        cleanup_prefix: str

        if target_type == ImageModerationTargetType.VIDEO_THUMBNAIL:
            destination_path = f"hls/{target_id}/thumb.{extension}"
            cleanup_prefix = f"hls/{target_id}/"
        else:
            destination_path = f"avatars/{target_id}/current.{extension}"
            cleanup_prefix = f"avatars/{target_id}/"

        await self.storage_service.copy_file(
            source_key=staging_path,
            destination_key=destination_path,
        )

        applied = False
        try:
            if target_type == ImageModerationTargetType.VIDEO_THUMBNAIL:
                video = await self.video_repo.get_by_id_for_update(target_id)
                if (
                    video is not None
                    and video.deleted_at is None
                    and video.pending_thumbnail_path == staging_path
                ):
                    previous_path = video.thumbnail_path
                    video.thumbnail_path = destination_path
                    video.pending_thumbnail_path = None
                    applied = True
                    notif = self.notification_service
                    await notif.create_image_moderation_notification(
                        recipient_id=video.owner_id,
                        notification_type=NotificationType.THUMBNAIL_APPROVED,
                        video_id=video.id,
                        video_caption=video.caption,
                    )
            else:
                user = await self.user_repo.get_by_id_for_update(target_id)
                if (
                    user is not None
                    and user.deleted_at is None
                    and user.is_active
                    and user.pending_avatar_path == staging_path
                ):
                    previous_path = user.avatar_url
                    user.avatar_url = destination_path
                    user.pending_avatar_path = None
                    applied = True
                    notif = self.notification_service
                    await notif.create_image_moderation_notification(
                        recipient_id=user.id,
                        notification_type=NotificationType.AVATAR_APPROVED,
                    )

            await self._complete_event(outbox_event_id)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        await self._cleanup_file(staging_path)
        if applied and previous_path and previous_path != destination_path:
            if previous_path.startswith(cleanup_prefix):
                await self._cleanup_file(previous_path)

    async def _reject_pending_image(
        self,
        *,
        target_type: ImageModerationTargetType,
        target_id: UUID,
        staging_path: str,
        outbox_event_id: UUID,
        reason: str | None = None,
    ) -> None:
        try:
            if target_type == ImageModerationTargetType.VIDEO_THUMBNAIL:
                video = await self.video_repo.get_by_id_for_update(target_id)
                if (
                    video is not None
                    and video.deleted_at is None
                    and video.pending_thumbnail_path == staging_path
                ):
                    video.pending_thumbnail_path = None
                    notif = self.notification_service
                    await notif.create_image_moderation_notification(
                        recipient_id=video.owner_id,
                        notification_type=NotificationType.THUMBNAIL_REJECTED,
                        video_id=video.id,
                        video_caption=video.caption,
                        reason=reason,
                    )
            else:
                user = await self.user_repo.get_by_id_for_update(target_id)
                if (
                    user is not None
                    and user.deleted_at is None
                    and user.is_active
                    and user.pending_avatar_path == staging_path
                ):
                    user.pending_avatar_path = None
                    notif = self.notification_service
                    await notif.create_image_moderation_notification(
                        recipient_id=user.id,
                        notification_type=NotificationType.AVATAR_REJECTED,
                        reason=reason,
                    )

            await self._complete_event(outbox_event_id)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        await self._cleanup_file(staging_path)

    async def mark_image_moderation_failed(
        self,
        *,
        target_type: ImageModerationTargetType,
        target_id: UUID,
        staging_path: str,
        outbox_event_id: UUID,
    ) -> None:
        try:
            if target_type == ImageModerationTargetType.VIDEO_THUMBNAIL:
                video = await self.video_repo.get_by_id_for_update(target_id)
                if (
                    video is not None
                    and video.deleted_at is None
                    and video.pending_thumbnail_path == staging_path
                ):
                    video.pending_thumbnail_path = None
                    notif = self.notification_service
                    await notif.create_image_moderation_notification(
                        recipient_id=video.owner_id,
                        notification_type=NotificationType.THUMBNAIL_REJECTED,
                        video_id=video.id,
                        video_caption=video.caption,
                        reason=(
                            "Hệ thống tạm thời không thể kiểm duyệt ảnh bìa. "
                            "Vui lòng thử lại sau."
                        ),
                    )
            else:
                user = await self.user_repo.get_by_id_for_update(target_id)
                if (
                    user is not None
                    and user.deleted_at is None
                    and user.is_active
                    and user.pending_avatar_path == staging_path
                ):
                    user.pending_avatar_path = None
                    notif = self.notification_service
                    await notif.create_image_moderation_notification(
                        recipient_id=user.id,
                        notification_type=NotificationType.AVATAR_REJECTED,
                        reason=(
                            "Hệ thống tạm thời không thể kiểm duyệt ảnh đại diện. "
                            "Vui lòng thử lại sau."
                        ),
                    )

            event = await self.outbox_repo.get_by_id_for_update(outbox_event_id)
            if event is not None:
                event.status = OutboxEventStatus.FAILED
                event.payload = None
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        await self._cleanup_file(staging_path)

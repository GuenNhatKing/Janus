import logging
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from redis.exceptions import RedisError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    NOTIFICATION_CACHE_SYNC_TASK,
    NOTIFICATION_CACHE_TTL_SECONDS,
)
from app.core.enums import (
    NotificationCategory,
    NotificationType,
    OutboxEventStatus,
)
from app.core.exceptions import NotificationNotFoundException
from app.models.notification import Notification
from app.models.video_comment_like import VideoCommentLike
from app.models.video_like import VideoLike
from app.repositories.base import Page
from app.repositories.notification import NotificationRepository
from app.repositories.outbox_event import OutboxEventRepository
from app.services.avatar_services import get_avatar_download_urls
from app.services.redis_services import RedisService
from app.services.storage_services import StorageService

logger = logging.getLogger(__name__)


def _notification_state_key(user_id: UUID) -> str:
    return f"notif:state:{user_id}"


def _format_like_message(
    actor_display_name: str,
    like_count: int,
    target_label: str,
) -> str:
    if like_count <= 1:
        return f"{actor_display_name} đã thích {target_label} của bạn."
    others = like_count - 1
    return (
        f"{actor_display_name} và {others} người khác "
        f"đã thích {target_label} của bạn ({like_count} lượt thích)."
    )


def _format_video_label(caption: str | None) -> str:
    clean = (caption or "").strip()
    if not clean:
        return "video của bạn"
    truncated = clean[:80] + ("…" if len(clean) > 80 else "")
    return f'video "{truncated}"'


def _format_comment_preview(content: str | None) -> str:
    clean = (content or "").strip()
    if not clean:
        return ""
    return clean[:80] + ("…" if len(clean) > 80 else "")


class NotificationCacheService:
    def __init__(self, redis_service: RedisService) -> None:
        self.redis = redis_service

    async def get_state(self, user_id: UUID) -> tuple[int, int] | None:
        key = _notification_state_key(user_id)
        try:
            data = await self.redis.get_hash_all(key)
        except (RedisError, OSError, TimeoutError):
            logger.warning(
                "Could not read notification cache for user %s",
                user_id,
                exc_info=True,
            )
            return None

        if not data or "unread" not in data or "version" not in data:
            return None
        try:
            return max(0, int(data["unread"])), max(0, int(data["version"]))
        except (TypeError, ValueError):
            return None

    async def set_state(
        self,
        user_id: UUID,
        unread_count: int,
        version: int,
        *,
        raise_on_error: bool = False,
    ) -> None:
        key = _notification_state_key(user_id)
        try:
            await self.redis.set_hash_data(
                key,
                {
                    "unread": str(max(0, unread_count)),
                    "version": str(max(1, version)),
                },
                expire_seconds=NOTIFICATION_CACHE_TTL_SECONDS,
            )
        except (RedisError, OSError, TimeoutError):
            if raise_on_error:
                raise
            logger.warning(
                "Could not write notification cache for user %s",
                user_id,
                exc_info=True,
            )

    async def sync_unread_count(
        self,
        user_id: UUID,
        unread_count: int,
        *,
        raise_on_error: bool = False,
    ) -> int:
        current = await self.get_state(user_id)
        next_version = (current[1] + 1) if current is not None else 1
        await self.set_state(
            user_id,
            unread_count,
            next_version,
            raise_on_error=raise_on_error,
        )
        return next_version


class NotificationService:
    def __init__(
        self,
        db: AsyncSession,
        storage_service: StorageService | None = None,
        redis_service: RedisService | None = None,
    ) -> None:
        self.db = db
        self.storage_service = storage_service
        self.cache_service = (
            NotificationCacheService(redis_service)
            if redis_service is not None
            else None
        )
        self.notification_repo = NotificationRepository(db)
        self.outbox_repo = OutboxEventRepository(db)

    async def get_unread_status(
        self,
        user_id: UUID,
        since_version: int | None = None,
    ) -> tuple[int, int, bool]:
        if self.cache_service is not None:
            cached = await self.cache_service.get_state(user_id)
            if cached is not None:
                unread_count, version = cached
                has_changes = (
                    True if since_version is None else since_version != version
                )
                return unread_count, version, has_changes

        unread_count = await self.notification_repo.count_unread(user_id)
        version = 1
        if self.cache_service is not None:
            await self.cache_service.set_state(user_id, unread_count, version)
        has_changes = True if since_version is None else since_version != version
        return unread_count, version, has_changes

    async def sync_user_cache(
        self,
        user_id: UUID,
        *,
        raise_on_error: bool = False,
    ) -> int:
        unread_count = await self.notification_repo.count_unread(user_id)
        if self.cache_service is not None:
            await self.cache_service.sync_unread_count(
                user_id,
                unread_count,
                raise_on_error=raise_on_error,
            )
        return unread_count

    async def enqueue_cache_sync(self, user_id: UUID) -> None:
        await self.outbox_repo.create(
            {
                "task_name": NOTIFICATION_CACHE_SYNC_TASK,
                "payload": {"user_id": str(user_id)},
                "status": OutboxEventStatus.PENDING,
            }
        )

    async def list_notifications(
        self,
        user_id: UUID,
        page: int,
        page_size: int,
        is_read: bool | None = None,
        category: NotificationCategory | None = None,
    ) -> tuple[Page[Notification], int]:
        result = await self.notification_repo.get_for_recipient(
            recipient_id=user_id,
            page=page,
            page_size=page_size,
            is_read=is_read,
            category=category,
        )
        unread_count = await self.notification_repo.count_unread(user_id)
        return result, unread_count

    async def get_actor_avatar_urls(
        self,
        notifications: list[Notification],
    ) -> dict[UUID, str | None]:
        if self.storage_service is None:
            return {}
        actors = [n.actor for n in notifications if n.actor is not None]
        if not actors:
            return {}
        unique_actors = {actor.id: actor for actor in actors}
        actor_ids = list(unique_actors.keys())
        urls = await get_avatar_download_urls(
            storage_service=self.storage_service,
            avatar_urls=[unique_actors[aid].avatar_url for aid in actor_ids],
        )
        return dict(zip(actor_ids, urls, strict=True))

    async def mark_as_read(
        self,
        notification_id: UUID,
        user_id: UUID,
    ) -> tuple[Notification, int]:
        notification = await self.notification_repo.get_by_id_and_recipient_for_update(
            notification_id=notification_id,
            recipient_id=user_id,
        )
        if notification is None:
            raise NotificationNotFoundException()

        changed = False
        try:
            if not notification.is_read:
                notification.is_read = True
                notification.read_at = datetime.now(timezone.utc)
                changed = True
                await self.db.commit()
                await self.db.refresh(notification)
        except Exception:
            await self.db.rollback()
            raise

        unread_count = await self.notification_repo.count_unread(user_id)
        if changed and self.cache_service is not None:
            await self.cache_service.sync_unread_count(user_id, unread_count)
        return notification, unread_count

    async def mark_all_read(self, user_id: UUID) -> int:
        try:
            updated = await self.notification_repo.mark_all_read(
                recipient_id=user_id,
                read_at=datetime.now(timezone.utc),
            )
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        if updated > 0 and self.cache_service is not None:
            await self.cache_service.sync_unread_count(user_id, 0)
        elif self.cache_service is not None:
            cached = await self.cache_service.get_state(user_id)
            if cached is None:
                await self.cache_service.set_state(user_id, 0, 1)
        return 0

    async def delete_notification(
        self,
        notification_id: UUID,
        user_id: UUID,
    ) -> int:
        notification = await self.notification_repo.get_by_id_and_recipient_for_update(
            notification_id=notification_id,
            recipient_id=user_id,
        )
        if notification is None:
            raise NotificationNotFoundException()

        try:
            await self.notification_repo.delete(notification)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        unread_count = await self.notification_repo.count_unread(user_id)
        if self.cache_service is not None:
            await self.cache_service.sync_unread_count(user_id, unread_count)
        return unread_count

    async def create_notification(
        self,
        *,
        recipient_id: UUID,
        category: NotificationCategory,
        notification_type: NotificationType,
        title: str,
        message: str,
        actor_id: UUID | None = None,
        actor_count: int = 1,
        video_id: UUID | None = None,
        comment_id: UUID | None = None,
        appeal_id: UUID | None = None,
        aggregation_key: str | None = None,
        payload: dict[str, Any] | None = None,
        via_outbox: bool = False,
    ) -> Notification:
        now = datetime.now(timezone.utc)
        if aggregation_key is not None:
            existing = await self.notification_repo.get_by_aggregation_key_for_update(
                recipient_id=recipient_id,
                aggregation_key=aggregation_key,
            )
            if existing is not None:
                existing.category = category
                existing.type = notification_type
                existing.title = title
                existing.message = message
                existing.actor_id = actor_id
                existing.actor_count = actor_count
                existing.video_id = video_id
                existing.comment_id = comment_id
                existing.appeal_id = appeal_id
                existing.payload = payload
                existing.is_read = False
                existing.read_at = None
                existing.updated_at = now
                await self.db.flush()
                if via_outbox:
                    await self.enqueue_cache_sync(recipient_id)
                return existing

        try:
            async with self.db.begin_nested():
                notification = await self.notification_repo.create(
                    {
                        "recipient_id": recipient_id,
                        "actor_id": actor_id,
                        "actor_count": actor_count,
                        "category": category,
                        "type": notification_type,
                        "title": title,
                        "message": message,
                        "video_id": video_id,
                        "comment_id": comment_id,
                        "appeal_id": appeal_id,
                        "aggregation_key": aggregation_key,
                        "payload": payload,
                        "is_read": False,
                        "read_at": None,
                        "created_at": now,
                        "updated_at": now,
                    }
                )
        except IntegrityError:
            if aggregation_key is None:
                raise
            existing = await self.notification_repo.get_by_aggregation_key_for_update(
                recipient_id=recipient_id,
                aggregation_key=aggregation_key,
            )
            if existing is None:
                raise
            existing.category = category
            existing.type = notification_type
            existing.title = title
            existing.message = message
            existing.actor_id = actor_id
            existing.actor_count = actor_count
            existing.video_id = video_id
            existing.comment_id = comment_id
            existing.appeal_id = appeal_id
            existing.payload = payload
            existing.is_read = False
            existing.read_at = None
            existing.updated_at = now
            await self.db.flush()
            notification = existing

        if via_outbox:
            await self.enqueue_cache_sync(recipient_id)
        return notification

    async def upsert_video_like_notification(
        self,
        *,
        video_id: UUID,
        owner_id: UUID,
        liker_id: UUID,
        liker_display_name: str,
        video_caption: str | None = None,
    ) -> Notification | None:
        if owner_id == liker_id:
            return None

        count_stmt = (
            select(func.count())
            .select_from(VideoLike)
            .where(
                VideoLike.video_id == video_id,
                VideoLike.user_id != owner_id,
            )
        )
        other_likes = max(1, int((await self.db.execute(count_stmt)).scalar_one()))
        message = _format_like_message(liker_display_name, other_likes, "video")
        payload: dict[str, Any] = {}
        if video_caption:
            payload["video_caption"] = video_caption[:120]

        return await self.create_notification(
            recipient_id=owner_id,
            category=NotificationCategory.SOCIAL,
            notification_type=NotificationType.VIDEO_LIKED,
            title="Lượt thích video mới",
            message=message,
            actor_id=liker_id,
            actor_count=other_likes,
            video_id=video_id,
            aggregation_key=f"VIDEO_LIKED:{video_id}",
            payload=payload or None,
        )

    async def upsert_comment_like_notification(
        self,
        *,
        video_id: UUID,
        comment_id: UUID,
        comment_author_id: UUID,
        liker_id: UUID,
        liker_display_name: str,
        comment_content: str | None = None,
    ) -> Notification | None:
        if comment_author_id == liker_id:
            return None

        count_stmt = (
            select(func.count())
            .select_from(VideoCommentLike)
            .where(
                VideoCommentLike.comment_id == comment_id,
                VideoCommentLike.author_id != comment_author_id,
            )
        )
        other_likes = max(1, int((await self.db.execute(count_stmt)).scalar_one()))
        message = _format_like_message(liker_display_name, other_likes, "bình luận")
        payload: dict[str, Any] = {}
        preview = _format_comment_preview(comment_content)
        if preview:
            payload["comment_preview"] = preview

        return await self.create_notification(
            recipient_id=comment_author_id,
            category=NotificationCategory.SOCIAL,
            notification_type=NotificationType.COMMENT_LIKED,
            title="Lượt thích bình luận mới",
            message=message,
            actor_id=liker_id,
            actor_count=other_likes,
            video_id=video_id,
            comment_id=comment_id,
            aggregation_key=f"COMMENT_LIKED:{comment_id}",
            payload=payload or None,
        )

    async def create_follow_notification(
        self,
        *,
        following_id: UUID,
        follower_id: UUID,
        follower_display_name: str,
    ) -> Notification | None:
        if following_id == follower_id:
            return None
        return await self.create_notification(
            recipient_id=following_id,
            category=NotificationCategory.SOCIAL,
            notification_type=NotificationType.NEW_FOLLOWER,
            title="Người theo dõi mới",
            message=f"{follower_display_name} đã bắt đầu theo dõi bạn.",
            actor_id=follower_id,
            actor_count=1,
            aggregation_key=f"NEW_FOLLOWER:{follower_id}",
        )

    async def create_video_status_notification(
        self,
        *,
        recipient_id: UUID,
        video_id: UUID,
        notification_type: NotificationType,
        video_caption: str | None = None,
        reason: str | None = None,
        via_outbox: bool = False,
    ) -> Notification:
        label = _format_video_label(video_caption)
        payload: dict[str, Any] = {}
        if video_caption:
            payload["video_caption"] = video_caption[:120]
        if reason:
            payload["reason"] = reason

        if notification_type == NotificationType.VIDEO_PUBLISHED:
            title = "Video đã được xuất bản"
            message = f"Chúc mừng! {label.capitalize()} đã được xuất bản công khai."
        elif notification_type == NotificationType.VIDEO_PENDING_REVIEW:
            title = "Video đang chờ hậu kiểm"
            message = (
                f"{label.capitalize()} cần kiểm duyệt viên xem xét thêm "
                "trước khi xuất bản."
            )
        elif notification_type == NotificationType.VIDEO_REJECTED:
            title = "Video bị từ chối"
            message = (
                f"{label.capitalize()} đã bị từ chối do vi phạm tiêu chuẩn cộng đồng."
            )
            if reason:
                message += f" Lý do: {reason}"
        else:
            title = "Xử lý video thất bại"
            message = (
                f"Quá trình xử lý {label} gặp sự cố. "
                "Vui lòng thử lại hoặc liên hệ quản trị viên."
            )
            if reason:
                message += f" Chi tiết: {reason}"

        return await self.create_notification(
            recipient_id=recipient_id,
            category=NotificationCategory.VIDEO_STATUS,
            notification_type=notification_type,
            title=title,
            message=message,
            video_id=video_id,
            payload=payload or None,
            via_outbox=via_outbox,
        )

    async def create_image_moderation_notification(
        self,
        *,
        recipient_id: UUID,
        notification_type: NotificationType,
        video_id: UUID | None = None,
        video_caption: str | None = None,
        reason: str | None = None,
    ) -> Notification:
        payload: dict[str, Any] = {}
        if video_caption:
            payload["video_caption"] = video_caption[:120]
        if reason:
            payload["reason"] = reason

        if notification_type == NotificationType.THUMBNAIL_APPROVED:
            label = _format_video_label(video_caption)
            title = "Ảnh bìa đã được áp dụng"
            message = (
                f"Ảnh bìa tùy chỉnh cho {label} đã vượt qua kiểm duyệt "
                "và được cập nhật."
            )
        elif notification_type == NotificationType.THUMBNAIL_REJECTED:
            label = _format_video_label(video_caption)
            title = "Ảnh bìa bị từ chối"
            message = (
                f"Ảnh bìa bạn tải lên cho {label} không đạt yêu cầu kiểm duyệt. "
                "Ảnh bìa cũ vẫn được giữ nguyên."
            )
            if reason:
                message += f" Lý do: {reason}"
        elif notification_type == NotificationType.AVATAR_APPROVED:
            title = "Ảnh đại diện đã được áp dụng"
            message = (
                "Ảnh đại diện mới của bạn đã vượt qua kiểm duyệt và được cập nhật."
            )
        else:
            title = "Ảnh đại diện bị từ chối"
            message = (
                "Ảnh đại diện bạn tải lên không đạt yêu cầu kiểm duyệt. "
                "Ảnh đại diện cũ vẫn được giữ nguyên."
            )
            if reason:
                message += f" Lý do: {reason}"

        return await self.create_notification(
            recipient_id=recipient_id,
            category=NotificationCategory.IMAGE_MODERATION,
            notification_type=notification_type,
            title=title,
            message=message,
            video_id=video_id,
            payload=payload or None,
            via_outbox=True,
        )

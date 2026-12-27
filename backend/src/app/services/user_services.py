import logging
from collections.abc import Sequence
from uuid import UUID, uuid4

from sqlalchemy import ColumnElement, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.nsfw.constants import NSFW_IMAGE_MODERATION_TASK
from app.core.constants import (
    AVATAR_DOWNLOAD_URL_EXPIRES_IN,
    AVATAR_MAX_SIZE_BYTES,
    AVATAR_UPLOAD_URL_EXPIRES_IN,
)
from app.core.enums import (
    ImageModerationTargetType,
    OutboxEventStatus,
    VideoStatus,
    VideoTrackingActionType,
    VideoVisibility,
)
from app.core.exceptions import (
    AvatarNotFoundException,
    AvatarTooLargeException,
    AvatarUploadEmptyException,
    AvatarUploadNotCompletedException,
    StorageError,
    UserCannotFollowSelfException,
    UsernameAlreadyExistsException,
    UserNotFoundException,
    VideoNotFoundException,
)
from app.models.user import User
from app.models.user_follow import UserFollow
from app.models.video import Video
from app.models.video_appeal import VideoAppeal
from app.models.video_report import VideoReport
from app.repositories.base import Page
from app.repositories.outbox_event import OutboxEventRepository
from app.repositories.user import UserRepository
from app.repositories.user_follow import UserFollowRepository
from app.repositories.video import VideoRepository
from app.repositories.video_appeal import VideoAppealRepository
from app.repositories.video_bookmark import VideoBookmarkRepository
from app.repositories.video_like import VideoLikeRepository
from app.repositories.video_report import VideoReportRepository
from app.schemas.user import (
    AvatarDownloadResponse,
    AvatarUploadRequest,
    AvatarUploadResponse,
    UserUpdateRequest,
)
from app.services.avatar_services import (
    get_avatar_download_urls as get_signed_avatar_download_urls,
)
from app.services.notification_services import NotificationService
from app.services.redis_services import RedisService
from app.services.storage_services import StorageService
from app.services.video_tracking_services import VideoTrackingService

AVATAR_MIME_TYPES = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}

logger = logging.getLogger(__name__)


class UserService:
    def __init__(
        self,
        db: AsyncSession,
        storage_service: StorageService,
        redis_service: RedisService | None = None,
    ) -> None:
        self.db = db
        self.storage_service = storage_service
        self.tracking_service = (
            VideoTrackingService(redis_service) if redis_service is not None else None
        )
        self.user_repo = UserRepository(db)
        self.user_follow_repo = UserFollowRepository(db)
        self.outbox_repo = OutboxEventRepository(db)
        self.notification_service = NotificationService(
            db,
            storage_service=storage_service,
            redis_service=redis_service,
        )
        self.video_repo = VideoRepository(db)
        self.video_like_repo = VideoLikeRepository(db)
        self.video_bookmark_repo = VideoBookmarkRepository(db)
        self.video_report_repo = VideoReportRepository(db)
        self.video_appeal_repo = VideoAppealRepository(db)

    async def create_avatar_upload_url(
        self,
        user: User,
        payload: AvatarUploadRequest,
    ) -> AvatarUploadResponse:
        extension = AVATAR_MIME_TYPES[payload.mime_type]
        update_path = f"avatars/{user.id}/update.{extension}"
        upload_url = await self.storage_service.generate_presigned_upload_url(
            key=update_path,
            content_type=payload.mime_type,
            expires_in=AVATAR_UPLOAD_URL_EXPIRES_IN,
        )
        return AvatarUploadResponse(
            upload_url=upload_url,
            expires_in=AVATAR_UPLOAD_URL_EXPIRES_IN,
        )

    async def complete_avatar_upload(
        self,
        user: User,
        mime_type: str,
    ) -> User:
        locked_user = await self.user_repo.get_by_id_for_update(user.id)
        if (
            locked_user is None
            or not locked_user.is_active
            or locked_user.deleted_at is not None
        ):
            raise UserNotFoundException()

        extension = AVATAR_MIME_TYPES[mime_type]
        update_path = f"avatars/{locked_user.id}/update.{extension}"
        pending_path = f"avatars/{locked_user.id}/pending_{uuid4().hex}.{extension}"

        size_bytes = await self.storage_service.get_file_size(update_path)
        if size_bytes is None:
            raise AvatarUploadNotCompletedException()
        if size_bytes == 0:
            raise AvatarUploadEmptyException()
        if size_bytes > AVATAR_MAX_SIZE_BYTES:
            raise AvatarTooLargeException()

        await self.storage_service.copy_file(
            source_key=update_path,
            destination_key=pending_path,
        )

        previous_pending_path = locked_user.pending_avatar_path
        try:
            locked_user.pending_avatar_path = pending_path
            await self.outbox_repo.create(
                {
                    "task_name": NSFW_IMAGE_MODERATION_TASK,
                    "payload": {
                        "target_type": ImageModerationTargetType.USER_AVATAR.value,
                        "target_id": str(locked_user.id),
                        "staging_path": pending_path,
                        "extension": extension,
                    },
                    "status": OutboxEventStatus.PENDING,
                }
            )
            await self.db.commit()
            await self.db.refresh(locked_user)
        except Exception:
            await self.db.rollback()
            try:
                await self.storage_service.delete_file(pending_path)
            except StorageError:
                logger.warning(
                    "Không thể xóa avatar pending sau rollback của user %s: %s",
                    locked_user.id,
                    pending_path,
                    exc_info=True,
                )
            raise

        if (
            previous_pending_path is not None
            and previous_pending_path != pending_path
            and previous_pending_path.startswith(f"avatars/{locked_user.id}/")
        ):
            try:
                await self.storage_service.delete_file(previous_pending_path)
            except StorageError:
                logger.warning(
                    "Không thể xóa avatar pending cũ của user %s: %s",
                    locked_user.id,
                    previous_pending_path,
                    exc_info=True,
                )

        try:
            await self.storage_service.delete_file(update_path)
        except StorageError:
            logger.warning(
                "Không thể xóa avatar update của user %s: %s",
                locked_user.id,
                update_path,
                exc_info=True,
            )

        return locked_user

    async def get_avatar_download_urls(
        self,
        avatar_urls: list[str | None],
    ) -> list[str | None]:
        return await get_signed_avatar_download_urls(
            storage_service=self.storage_service,
            avatar_urls=avatar_urls,
        )

    async def get_avatar_download_url(self, avatar_url: str | None) -> str | None:
        return (await self.get_avatar_download_urls([avatar_url]))[0]

    async def get_avatar_download_response(
        self,
        user_id: UUID,
    ) -> AvatarDownloadResponse:
        user = await self.get_user(user_id)
        if user.avatar_url is None:
            raise AvatarNotFoundException()

        download_url = await self.get_avatar_download_url(user.avatar_url)
        if download_url is None:
            raise AvatarNotFoundException()

        expires_in = (
            AVATAR_DOWNLOAD_URL_EXPIRES_IN
            if user.avatar_url.startswith("avatars/")
            else None
        )
        return AvatarDownloadResponse(
            download_url=download_url,
            expires_in=expires_in,
        )

    async def list_users(
        self,
        page: int,
        page_size: int,
        search: str | None,
    ) -> Page[User]:
        conditions = [
            User.is_active.is_(True),
            User.deleted_at.is_(None),
        ]

        if search is not None and search.strip():
            search_pattern = f"%{search.strip()}%"
            conditions.append(
                or_(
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

    async def get_user(self, user_id: UUID) -> User:
        user = await self.user_repo.get_by_id(user_id)
        if user is None or not user.is_active or user.deleted_at is not None:
            raise UserNotFoundException()

        return user

    async def update_me(
        self,
        user: User,
        payload: UserUpdateRequest,
    ) -> User:
        update_data = payload.model_dump(exclude_unset=True)
        if not update_data:
            return user

        username = update_data.get("username")
        if username is not None and await self.user_repo.exists(
            [
                User.username == username,
                User.id != user.id,
            ]
        ):
            raise UsernameAlreadyExistsException()

        try:
            await self.user_repo.update(user, update_data)
            await self.db.commit()
            await self.db.refresh(user)
        except IntegrityError:
            await self.db.rollback()
            if username is not None and await self.user_repo.exists(
                [User.username == username, User.id != user.id]
            ):
                raise UsernameAlreadyExistsException() from None
            raise
        except Exception:
            await self.db.rollback()
            raise

        return user

    async def get_user_videos(
        self,
        user_id: UUID,
        current_user: User | None,
        page: int,
        page_size: int,
        search: str | None,
        status: VideoStatus | None,
        visibility: VideoVisibility | None,
    ) -> Page[Video]:
        user = await self.get_user(user_id)
        conditions = [
            Video.owner_id == user.id,
            Video.deleted_at.is_(None),
        ]

        is_owner = current_user is not None and current_user.id == user.id
        if not is_owner:
            conditions.extend(
                [
                    Video.visibility == VideoVisibility.PUBLIC,
                    Video.status == VideoStatus.PUBLISHED,
                ]
            )

        if status is not None:
            conditions.append(Video.status == status)

        if visibility is not None:
            conditions.append(Video.visibility == visibility)

        if search is not None and search.strip():
            search_pattern = f"%{search.strip()}%"
            conditions.append(
                or_(
                    Video.caption.ilike(search_pattern),
                    Video.description.ilike(search_pattern),
                )
            )

        return await self.video_repo.get_with_pagination(
            page=page,
            page_size=page_size,
            order_by=[Video.created_at.desc(), Video.id.desc()],
            conditions=conditions,
        )

    async def get_user_followings(
        self,
        user_id: UUID,
        page: int,
        page_size: int,
        search: str | None = None,
    ) -> Page[User]:
        user = await self.get_user(user_id)
        return await self.user_follow_repo.get_followings(
            user_id=user.id,
            page=page,
            page_size=page_size,
            search=search,
        )

    async def get_user_followers(
        self,
        user_id: UUID,
        page: int,
        page_size: int,
        search: str | None = None,
    ) -> Page[User]:
        user = await self.get_user(user_id)
        return await self.user_follow_repo.get_followers(
            user_id=user.id,
            page=page,
            page_size=page_size,
            search=search,
        )

    async def get_following_user_ids(
        self,
        current_user: User | None,
        target_user_ids: Sequence[UUID],
    ) -> set[UUID]:
        if current_user is None or not target_user_ids:
            return set()
        return await self.user_follow_repo.get_following_user_ids(
            follower_id=current_user.id,
            target_user_ids=target_user_ids,
        )

    async def follow_user(
        self,
        follower: User,
        following_id: UUID,
        source_video_id: UUID | None = None,
    ) -> None:
        follower_id = follower.id
        if follower_id == following_id:
            raise UserCannotFollowSelfException()

        following = await self.user_repo.get_by_id_for_update(following_id)
        if (
            following is None
            or not following.is_active
            or following.deleted_at is not None
        ):
            raise UserNotFoundException()

        conditions = [
            UserFollow.follower_id == follower_id,
            UserFollow.following_id == following.id,
        ]
        if await self.user_follow_repo.exists(conditions):
            await self.db.commit()
            return

        if source_video_id is not None:
            source_video = await self.video_repo.get_by_id(source_video_id)
            if (
                source_video is None
                or source_video.deleted_at is not None
                or source_video.owner_id != following.id
                or source_video.status != VideoStatus.PUBLISHED
                or source_video.visibility != VideoVisibility.PUBLIC
            ):
                raise VideoNotFoundException()

        try:
            await self.user_follow_repo.create(
                {
                    "follower_id": follower_id,
                    "following_id": following.id,
                }
            )
            await self.notification_service.create_follow_notification(
                following_id=following.id,
                follower_id=follower_id,
                follower_display_name=follower.display_name,
            )
            await self.db.commit()
        except IntegrityError:
            await self.db.rollback()
            if await self.user_follow_repo.exists(conditions):
                return
            raise
        except Exception:
            await self.db.rollback()
            raise

        await self.notification_service.sync_user_cache(following_id)

        if self.tracking_service is not None:
            if source_video_id is None:
                source_video_id = (
                    await self.tracking_service.find_recent_video_by_owner(
                        user_id=follower_id,
                        owner_id=following_id,
                    )
                )
            await self.tracking_service.record_event(
                user_id=follower_id,
                video_id=source_video_id,
                action_type=VideoTrackingActionType.FOLLOW,
            )

    async def unfollow_user(self, follower: User, following_id: UUID) -> None:
        if follower.id == following_id:
            raise UserCannotFollowSelfException()

        following = await self.get_user(following_id)
        try:
            await self.user_follow_repo.delete_follow(
                follower_id=follower.id,
                following_id=following.id,
            )
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

    def _visible_video_conditions(self, user: User) -> list[ColumnElement[bool]]:
        return [
            Video.deleted_at.is_(None),
            or_(
                Video.owner_id == user.id,
                (
                    (Video.visibility == VideoVisibility.PUBLIC)
                    & (Video.status == VideoStatus.PUBLISHED)
                ),
            ),
        ]

    async def get_liked_videos(
        self,
        user: User,
        page: int,
        page_size: int,
    ) -> Page[Video]:
        return await self.video_like_repo.get_videos_by_user(
            user_id=user.id,
            page=page,
            page_size=page_size,
            conditions=self._visible_video_conditions(user),
        )

    async def get_bookmarked_videos(
        self,
        user: User,
        page: int,
        page_size: int,
    ) -> Page[Video]:
        return await self.video_bookmark_repo.get_videos_by_user(
            user_id=user.id,
            page=page,
            page_size=page_size,
            conditions=self._visible_video_conditions(user),
        )

    async def get_my_reports(
        self,
        user: User,
        page: int,
        page_size: int,
    ) -> Page[VideoReport]:
        return await self.video_report_repo.get_with_pagination(
            page=page,
            page_size=page_size,
            order_by=[VideoReport.created_at.desc(), VideoReport.id.desc()],
            conditions=[VideoReport.reporter_id == user.id],
        )

    async def get_my_appeals(
        self,
        user: User,
        page: int,
        page_size: int,
        video_id: UUID | None = None,
    ) -> Page[VideoAppeal]:
        conditions = [VideoAppeal.appellant_id == user.id]
        if video_id is not None:
            conditions.append(VideoAppeal.video_id == video_id)

        return await self.video_appeal_repo.get_with_pagination(
            page=page,
            page_size=page_size,
            order_by=[VideoAppeal.created_at.desc(), VideoAppeal.id.desc()],
            conditions=conditions,
        )

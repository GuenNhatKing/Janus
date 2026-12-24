import logging
import re
from uuid import UUID, uuid4

from sqlalchemy import ColumnElement, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    AVATAR_DOWNLOAD_URL_EXPIRES_IN,
    AVATAR_MAX_SIZE_BYTES,
    AVATAR_STORAGE_PATH_PATTERN,
    AVATAR_UPLOAD_URL_EXPIRES_IN,
)
from app.core.enums import VideoStatus, VideoTrackingActionType, VideoVisibility
from app.core.exceptions import (
    AvatarNotFoundException,
    AvatarTooLargeException,
    AvatarUploadEmptyException,
    AvatarUploadNotCompletedException,
    InvalidAvatarPathException,
    StorageError,
    UserCannotFollowSelfException,
    UserNotFoundException,
    UsernameAlreadyExistsException,
    VideoNotFoundException,
)
from app.models.user import User
from app.models.user_follow import UserFollow
from app.models.video import Video
from app.models.video_appeal import VideoAppeal
from app.models.video_report import VideoReport
from app.repositories.base import Page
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
        self.video_repo = VideoRepository(db)
        self.video_like_repo = VideoLikeRepository(db)
        self.video_bookmark_repo = VideoBookmarkRepository(db)
        self.video_report_repo = VideoReportRepository(db)
        self.video_appeal_repo = VideoAppealRepository(db)

    @staticmethod
    def _is_owned_avatar_path(user_id: UUID, storage_path: str) -> bool:
        return (
            re.fullmatch(
                rf"avatars/{re.escape(str(user_id))}/[0-9a-f]{{32}}\.(?:jpg|png|webp)",
                storage_path,
            )
            is not None
        )

    async def create_avatar_upload_url(
        self,
        user: User,
        payload: AvatarUploadRequest,
    ) -> AvatarUploadResponse:
        extension = AVATAR_MIME_TYPES[payload.mime_type]
        storage_path = f"avatars/{user.id}/{uuid4().hex}.{extension}"
        upload_url = await self.storage_service.generate_presigned_upload_url(
            key=storage_path,
            content_type=payload.mime_type,
            expires_in=AVATAR_UPLOAD_URL_EXPIRES_IN,
        )
        return AvatarUploadResponse(
            upload_url=upload_url,
            storage_path=storage_path,
            expires_in=AVATAR_UPLOAD_URL_EXPIRES_IN,
        )

    async def complete_avatar_upload(
        self,
        user: User,
        storage_path: str,
    ) -> User:
        locked_user = await self.user_repo.get_by_id_for_update(user.id)
        if (
            locked_user is None
            or not locked_user.is_active
            or locked_user.deleted_at is not None
        ):
            raise UserNotFoundException()
        if not self._is_owned_avatar_path(locked_user.id, storage_path):
            raise InvalidAvatarPathException()

        size_bytes = await self.storage_service.get_file_size(storage_path)
        if size_bytes is None:
            raise AvatarUploadNotCompletedException()
        if size_bytes == 0:
            raise AvatarUploadEmptyException()
        if size_bytes > AVATAR_MAX_SIZE_BYTES:
            raise AvatarTooLargeException()

        previous_avatar_path = locked_user.avatar_url
        try:
            locked_user.avatar_url = storage_path
            await self.db.commit()
            await self.db.refresh(locked_user)
        except Exception:
            await self.db.rollback()
            raise

        if (
            previous_avatar_path is not None
            and previous_avatar_path != storage_path
            and self._is_owned_avatar_path(locked_user.id, previous_avatar_path)
        ):
            try:
                await self.storage_service.delete_file(previous_avatar_path)
            except StorageError:
                logger.warning(
                    "Không thể xóa avatar cũ của user %s: %s",
                    locked_user.id,
                    previous_avatar_path,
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
            if re.fullmatch(AVATAR_STORAGE_PATH_PATTERN, user.avatar_url)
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

        avatar_url = update_data.get("avatar_url")
        if avatar_url is not None and avatar_url.startswith("avatars/"):
            if not self._is_owned_avatar_path(user.id, avatar_url):
                raise InvalidAvatarPathException()
            size_bytes = await self.storage_service.get_file_size(avatar_url)
            if size_bytes is None:
                raise AvatarUploadNotCompletedException()
            if size_bytes == 0:
                raise AvatarUploadEmptyException()
            if size_bytes > AVATAR_MAX_SIZE_BYTES:
                raise AvatarTooLargeException()

        username = update_data.get("username")
        if username is not None and await self.user_repo.exists(
            [
                User.username == username,
                User.id != user.id,
            ]
        ):
            raise UsernameAlreadyExistsException()

        previous_avatar_path = user.avatar_url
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

        if (
            previous_avatar_path is not None
            and previous_avatar_path != user.avatar_url
            and self._is_owned_avatar_path(user.id, previous_avatar_path)
        ):
            try:
                await self.storage_service.delete_file(previous_avatar_path)
            except StorageError:
                logger.warning(
                    "Không thể xóa avatar cũ của user %s: %s",
                    user.id,
                    previous_avatar_path,
                    exc_info=True,
                )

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
    ) -> Page[User]:
        user = await self.get_user(user_id)
        return await self.user_follow_repo.get_followings(
            user_id=user.id,
            page=page,
            page_size=page_size,
        )

    async def get_user_followers(
        self,
        user_id: UUID,
        page: int,
        page_size: int,
    ) -> Page[User]:
        user = await self.get_user(user_id)
        return await self.user_follow_repo.get_followers(
            user_id=user.id,
            page=page,
            page_size=page_size,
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
            await self.db.commit()
        except IntegrityError:
            await self.db.rollback()
            if await self.user_follow_repo.exists(conditions):
                return
            raise
        except Exception:
            await self.db.rollback()
            raise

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
    ) -> Page[VideoAppeal]:
        return await self.video_appeal_repo.get_with_pagination(
            page=page,
            page_size=page_size,
            order_by=[VideoAppeal.created_at.desc(), VideoAppeal.id.desc()],
            conditions=[VideoAppeal.appellant_id == user.id],
        )

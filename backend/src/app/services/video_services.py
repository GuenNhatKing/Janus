import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Literal
from urllib.parse import urlencode
from uuid import UUID, uuid4

import jwt
from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.nsfw.constants import NSFW_IMAGE_MODERATION_TASK
from app.core.config import settings
from app.core.constants import (
    PLAYBACK_TOKEN_EXPIRE_SECONDS,
    THUMBNAIL_MAX_SIZE_BYTES,
    VIDEO_EMBEDDING_SYNC_TASK,
    VIDEO_PROCESSING_TASK,
)
from app.core.enums import (
    AppealStatus,
    ImageModerationTargetType,
    JobName,
    JobStatus,
    NotificationCategory,
    NotificationType,
    OutboxEventStatus,
    ReportStatus,
    ThumbnailMimeType,
    UserRole,
    VideoStatus,
    VideoTrackingActionType,
    VideoVisibility,
)
from app.core.exceptions import (
    InvalidCommentParentException,
    InvalidHLSPlaylistException,
    InvalidPlaybackTokenException,
    InvalidThumbnailPathException,
    InvalidVideoPlaylistPathException,
    InvalidVideoUpdateException,
    LabelNotFoundException,
    StorageError,
    ThumbnailNotFoundException,
    ThumbnailTooLargeException,
    ThumbnailUploadEmptyException,
    UploadingJobNotFoundException,
    UserNotFoundException,
    UserSuspendedException,
    VideoAppealAlreadyOpenException,
    VideoAppealNotAllowedException,
    VideoCommentNotFoundException,
    VideoCommentReportAlreadyExistsException,
    VideoCommentsDisabledException,
    VideoForbiddenException,
    VideoNotFoundException,
    VideoPlaybackNotReadyException,
    VideoReportAlreadyExistsException,
    VideoThumbnailUpdateNotAllowedException,
    VideoUploadEmptyException,
    VideoUploadNotCompletedException,
    VideoUploadURLNotAllowedException,
)
from app.core.messages import VideoMessage
from app.core.security import create_playback_token, decode_token
from app.models.ai_moderation import AIModeration
from app.models.label import Label
from app.models.user import User
from app.models.video import Video
from app.models.video_appeal import VideoAppeal
from app.models.video_comment import VideoComment
from app.models.video_comment_report import VideoCommentReport
from app.models.video_report import VideoReport
from app.repositories.ai_moderation import AIModerationRepository
from app.repositories.base import Page
from app.repositories.label import LabelRepository
from app.repositories.outbox_event import OutboxEventRepository
from app.repositories.user import UserRepository
from app.repositories.user_moderation_action import UserModerationActionRepository
from app.repositories.video import VideoRepository
from app.repositories.video_appeal import VideoAppealRepository
from app.repositories.video_bookmark import VideoBookmarkRepository
from app.repositories.video_comment import VideoCommentRepository
from app.repositories.video_comment_like import VideoCommentLikeRepository
from app.repositories.video_comment_report import VideoCommentReportRepository
from app.repositories.video_job import VideoJobRepository
from app.repositories.video_label import VideoLabelRepository
from app.repositories.video_like import VideoLikeRepository
from app.repositories.video_report import VideoReportRepository
from app.schemas.video import (
    ThumbnailUploadResponse,
    VideoAppealCreateRequest,
    VideoCommentCreateRequest,
    VideoCommentReportCreateRequest,
    VideoCommentUpdateRequest,
    VideoCreateRequest,
    VideoPlaybackResponse,
    VideoReportCreateRequest,
    VideoUpdateRequest,
    VideoUploadCompleteResponse,
    VideoUploadResponse,
)
from app.schemas.video_tracking import VideoViewCreateRequest
from app.services.notification_services import NotificationService
from app.services.redis_services import RedisService
from app.services.storage_services import StorageService
from app.services.video_embedding_services import VideoEmbeddingService
from app.services.video_tracking_services import (
    VideoFeedIndexService,
    VideoTrackingService,
)

logger = logging.getLogger(__name__)

PRESIGNED_URL_EXPIRES_IN = 600
THUMBNAIL_EXTENSIONS: dict[ThumbnailMimeType, str] = {
    ThumbnailMimeType.JPEG: "jpg",
    ThumbnailMimeType.PNG: "png",
    ThumbnailMimeType.WEBP: "webp",
}
PLAYLIST_PATH_PATTERN = r"(?:master\.m3u8|[0-9]+p/index\.m3u8)"
MASTER_PLAYLIST_URI_PATTERN = r"[0-9]+p/index\.m3u8"
SEGMENT_URI_PATTERN = r"segment_[0-9]{5}\.ts"
URI_ATTRIBUTE_PATTERN = r'URI="([^"]*)"'


class VideoService:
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
        self.feed_index_service = (
            VideoFeedIndexService(redis_service) if redis_service is not None else None
        )
        self.notification_service = NotificationService(
            db,
            storage_service=storage_service,
            redis_service=redis_service,
        )
        self.video_repo = VideoRepository(db)
        self.embedding_service = VideoEmbeddingService(db)
        self.user_repo = UserRepository(db)
        self.user_action_repo = UserModerationActionRepository(db)
        self.video_job_repo = VideoJobRepository(db)
        self.outbox_repo = OutboxEventRepository(db)
        self.label_repo = LabelRepository(db)
        self.video_label_repo = VideoLabelRepository(db)
        self.video_like_repo = VideoLikeRepository(db)
        self.video_bookmark_repo = VideoBookmarkRepository(db)
        self.video_comment_repo = VideoCommentRepository(db)
        self.video_comment_report_repo = VideoCommentReportRepository(db)
        self.video_comment_like_repo = VideoCommentLikeRepository(db)
        self.video_report_repo = VideoReportRepository(db)
        self.video_appeal_repo = VideoAppealRepository(db)
        self.ai_moderation_repo = AIModerationRepository(db)

    async def _sync_feed_index(self, video_id: UUID) -> None:
        if self.feed_index_service is None:
            return
        video = await self.video_repo.get_by_id(video_id)
        if video is None:
            return
        labels = await self.video_label_repo.get_labels_by_video_id(video.id)
        await self.feed_index_service.sync_video(video, labels)

    @staticmethod
    def _get_source_path(video_id: UUID) -> str:
        return f"raw/{video_id}/source.mp4"

    @staticmethod
    def _get_thumbnail_path(
        video_id: UUID,
        mime_type: ThumbnailMimeType = ThumbnailMimeType.JPEG,
    ) -> str:
        extension = THUMBNAIL_EXTENSIONS[mime_type]
        return f"hls/{video_id}/thumb.{extension}"

    @staticmethod
    def _get_thumbnail_update_path(
        video_id: UUID,
        mime_type: ThumbnailMimeType = ThumbnailMimeType.JPEG,
    ) -> str:
        extension = THUMBNAIL_EXTENSIONS[mime_type]
        return f"hls/{video_id}/thumb_update.{extension}"

    @classmethod
    def _get_allowed_thumbnail_update_paths(cls, video_id: UUID) -> dict[str, str]:
        return {
            cls._get_thumbnail_update_path(video_id, mime_type): THUMBNAIL_EXTENSIONS[
                mime_type
            ]
            for mime_type in ThumbnailMimeType
        }

    @staticmethod
    def _ensure_video_is_visible(
        video: Video,
        current_user: User | None,
    ) -> None:
        is_owner = current_user is not None and video.owner_id == current_user.id
        is_public = (
            video.visibility == VideoVisibility.PUBLIC
            and video.status == VideoStatus.PUBLISHED
        )
        if not is_owner and not is_public:
            raise VideoNotFoundException()

    @staticmethod
    def _is_moderator_or_admin(user: User | None) -> bool:
        return user is not None and user.role in {
            UserRole.MODERATOR,
            UserRole.ADMIN,
            UserRole.SUPER_ADMIN,
        }

    async def _get_owned_video(self, video_id: UUID, owner_id: UUID) -> Video:
        video = await self.video_repo.get_by_id(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()
        if video.owner_id != owner_id:
            raise VideoForbiddenException()
        return video

    async def _get_owned_video_for_update(
        self,
        video_id: UUID,
        owner_id: UUID,
    ) -> Video:
        video = await self.video_repo.get_by_id_for_update(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()
        if video.owner_id != owner_id:
            raise VideoForbiddenException()
        return video

    async def _get_visible_video_for_update(
        self,
        video_id: UUID,
        current_user: User,
    ) -> Video:
        video = await self.video_repo.get_by_id_for_update(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()

        self._ensure_video_is_visible(video, current_user)
        return video

    async def _ensure_user_can_post(self, user: User) -> None:
        locked_user = await self.user_repo.get_by_id_for_update(user.id)
        if locked_user is None or locked_user.deleted_at is not None:
            raise UserNotFoundException()
        expires_at = await self.user_action_repo.get_active_suspension_expires_at(
            user_id=user.id,
            now=datetime.now(timezone.utc),
        )
        if expires_at is None:
            return
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        raise UserSuspendedException(expires_at)

    async def create_video(
        self,
        owner: User,
        payload: VideoCreateRequest,
    ) -> VideoUploadResponse:
        video_id = uuid4()
        storage_path = self._get_source_path(video_id)

        try:
            await self._ensure_user_can_post(owner)
            video = await self.video_repo.create(
                {
                    "id": video_id,
                    "owner_id": owner.id,
                    "storage_path": storage_path,
                    "mime_type": payload.mime_type.value,
                    "caption": payload.caption,
                    "description": payload.description,
                    "visibility": payload.visibility,
                    "allow_comments": payload.allow_comments,
                    "status": VideoStatus.UPLOADING,
                }
            )
            await self.video_job_repo.create(
                {
                    "video_id": video.id,
                    "job_name": JobName.UPLOADING,
                    "status": JobStatus.PENDING,
                }
            )
            upload_url = await self.storage_service.generate_presigned_upload_url(
                key=storage_path,
                content_type=payload.mime_type.value,
                expires_in=PRESIGNED_URL_EXPIRES_IN,
            )
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        return VideoUploadResponse(
            video_id=video_id,
            upload_url=upload_url,
            storage_path=storage_path,
            expires_in=PRESIGNED_URL_EXPIRES_IN,
        )

    async def renew_upload_url(
        self,
        video_id: UUID,
        owner_id: UUID,
    ) -> VideoUploadResponse:
        video = await self._get_owned_video_for_update(video_id, owner_id)
        if video.status != VideoStatus.UPLOADING:
            raise VideoUploadURLNotAllowedException()

        upload_url = await self.storage_service.generate_presigned_upload_url(
            key=video.storage_path,
            content_type=video.mime_type,
            expires_in=PRESIGNED_URL_EXPIRES_IN,
        )
        return VideoUploadResponse(
            video_id=video.id,
            upload_url=upload_url,
            storage_path=video.storage_path,
            expires_in=PRESIGNED_URL_EXPIRES_IN,
        )

    async def complete_upload(
        self,
        video_id: UUID,
        owner_id: UUID,
    ) -> VideoUploadCompleteResponse:
        video = await self._get_owned_video_for_update(video_id, owner_id)
        if video.status != VideoStatus.UPLOADING:
            return VideoUploadCompleteResponse(
                message=VideoMessage.UPLOAD_ALREADY_CONFIRMED.value,
                video_status=video.status,
            )

        upload_job = await self.video_job_repo.get_latest_by_video_and_job_name(
            video_id=video.id,
            job_name=JobName.UPLOADING,
        )
        if upload_job is None:
            raise UploadingJobNotFoundException()
        size_bytes = await self.storage_service.get_file_size(video.storage_path)
        if size_bytes is None:
            raise VideoUploadNotCompletedException()
        if size_bytes == 0:
            raise VideoUploadEmptyException()

        try:
            video.size_bytes = size_bytes
            upload_job.status = JobStatus.SUCCEEDED
            upload_job.completed_at = datetime.now(timezone.utc)
            upload_job.error_message = None
            transcoding_job = await self.video_job_repo.get_latest_by_video_and_job_name(
                video_id=video.id,
                job_name=JobName.TRANSCODING,
            )
            if transcoding_job is None:
                transcoding_job = await self.video_job_repo.create(
                    {
                        "video_id": video.id,
                        "job_name": JobName.TRANSCODING,
                        "status": JobStatus.PENDING,
                    }
                )
                event = await self.outbox_repo.create(
                    {
                        "task_name": VIDEO_PROCESSING_TASK,
                        "payload": {
                            "video_id": str(video.id),
                            "video_job_id": str(transcoding_job.id),
                        },
                        "status": OutboxEventStatus.PENDING,
                    }
                )
                transcoding_job.active_outbox_event_id = event.id
            video.status = VideoStatus.TRANSCODING
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        return VideoUploadCompleteResponse(
            message=VideoMessage.UPLOAD_COMPLETED.value,
            video_status=VideoStatus.TRANSCODING,
        )

    async def create_thumbnail_upload_url(
        self,
        video_id: UUID,
        owner_id: UUID,
        mime_type: ThumbnailMimeType = ThumbnailMimeType.JPEG,
    ) -> ThumbnailUploadResponse:
        video = await self._get_owned_video(video_id, owner_id)
        if video.status != VideoStatus.PUBLISHED:
            raise VideoThumbnailUpdateNotAllowedException()
        thumbnail_path = self._get_thumbnail_update_path(video.id, mime_type)
        upload_url = await self.storage_service.generate_presigned_upload_url(
            key=thumbnail_path,
            content_type=mime_type.value,
            expires_in=PRESIGNED_URL_EXPIRES_IN,
        )
        return ThumbnailUploadResponse(
            upload_url=upload_url,
            thumbnail_path=thumbnail_path,
            expires_in=PRESIGNED_URL_EXPIRES_IN,
        )

    async def create_playback(
        self,
        video_id: UUID,
        current_user: User | None,
    ) -> VideoPlaybackResponse:
        video = await self.video_repo.get_by_id(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()

        is_owner = current_user is not None and video.owner_id == current_user.id
        is_public = (
            video.visibility == VideoVisibility.PUBLIC
            and video.status == VideoStatus.PUBLISHED
        )
        is_moderator = self._is_moderator_or_admin(current_user)
        if not is_owner and not is_public and not is_moderator:
            raise VideoNotFoundException()

        expected_master_path = f"hls/{video.id}/master.m3u8"
        if video.hls_master_path != expected_master_path:
            raise VideoPlaybackNotReadyException()

        token, _ = create_playback_token(
            video_id=video.id,
            user_id=current_user.id if current_user is not None else None,
            expires_delta=timedelta(seconds=PLAYBACK_TOKEN_EXPIRE_SECONDS),
        )
        playback_url = (
            f"/api/v1/videos/{video.id}/hls/master.m3u8?"
            f"{urlencode({'token': token})}"
        )
        return VideoPlaybackResponse(
            playback_url=playback_url,
            expires_in=PLAYBACK_TOKEN_EXPIRE_SECONDS,
        )

    def _decode_playback_token(
        self,
        video_id: UUID,
        token: str,
    ) -> tuple[UUID | None, int]:
        try:
            payload = decode_token(token)
        except jwt.InvalidTokenError:
            raise InvalidPlaybackTokenException() from None

        if (
            payload.get("type") != "playback"
            or payload.get("video_id") != str(video_id)
        ):
            raise InvalidPlaybackTokenException()

        expires_at = payload.get("exp")
        if type(expires_at) not in {int, float}:
            raise InvalidPlaybackTokenException()
        expires_in = int(expires_at - datetime.now(timezone.utc).timestamp())
        if expires_in <= 0:
            raise InvalidPlaybackTokenException()

        subject = payload.get("sub")
        if subject is None:
            return None, expires_in
        try:
            return UUID(subject), expires_in
        except (TypeError, ValueError):
            raise InvalidPlaybackTokenException() from None

    async def _get_playback_resource_url(
        self,
        video_id: UUID,
        playlist_path: str,
        resource_path: str,
        token: str,
        expires_in: int,
    ) -> str:
        if playlist_path == "master.m3u8":
            if not re.fullmatch(MASTER_PLAYLIST_URI_PATTERN, resource_path):
                raise InvalidHLSPlaylistException(playlist_path)
            return (
                f"/api/v1/videos/{video_id}/hls/{resource_path}?"
                f"{urlencode({'token': token})}"
            )

        if not re.fullmatch(SEGMENT_URI_PATTERN, resource_path):
            raise InvalidHLSPlaylistException(playlist_path)
        profile_path = playlist_path.rsplit("/", 1)[0]
        key = f"hls/{video_id}/{profile_path}/{resource_path}"
        return await self.storage_service.generate_presigned_download_url(
            key=key,
            expires_in=expires_in,
        )

    async def get_hls_playlist(
        self,
        video_id: UUID,
        playlist_path: str,
        token: str,
    ) -> str:
        if not re.fullmatch(PLAYLIST_PATH_PATTERN, playlist_path):
            raise InvalidVideoPlaylistPathException()

        token_user_id, expires_in = self._decode_playback_token(video_id, token)
        video = await self.video_repo.get_by_id(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()

        is_owner = token_user_id == video.owner_id
        is_public = (
            video.visibility == VideoVisibility.PUBLIC
            and video.status == VideoStatus.PUBLISHED
        )
        is_moderator = False
        if not is_owner and not is_public and token_user_id is not None:
            playback_user = await self.user_repo.get_by_id(token_user_id)
            is_moderator = (
                playback_user is not None
                and playback_user.deleted_at is None
                and playback_user.is_active
                and playback_user.is_email_verified
                and self._is_moderator_or_admin(playback_user)
            )
        if not is_owner and not is_public and not is_moderator:
            raise VideoNotFoundException()
        if video.hls_master_path != f"hls/{video.id}/master.m3u8":
            raise VideoPlaybackNotReadyException()

        key = f"hls/{video.id}/{playlist_path}"
        playlist_bytes = await self.storage_service.download_bytes(key)
        try:
            content = playlist_bytes.decode("utf-8")
        except UnicodeDecodeError:
            raise InvalidHLSPlaylistException(playlist_path) from None

        rewritten_lines: list[str] = []
        resource_count = 0
        for raw_line in content.splitlines():
            line = raw_line.strip()
            if not line:
                continue

            if line.startswith("#"):
                matches = list(re.finditer(URI_ATTRIBUTE_PATTERN, line))
                if "URI=" in line and not matches:
                    raise InvalidHLSPlaylistException(playlist_path)
                for match in reversed(matches):
                    resource_url = await self._get_playback_resource_url(
                        video_id=video.id,
                        playlist_path=playlist_path,
                        resource_path=match.group(1),
                        token=token,
                        expires_in=expires_in,
                    )
                    line = (
                        line[:match.start(1)]
                        + resource_url
                        + line[match.end(1):]
                    )
                    resource_count += 1
                rewritten_lines.append(line)
                continue

            resource_url = await self._get_playback_resource_url(
                video_id=video.id,
                playlist_path=playlist_path,
                resource_path=line,
                token=token,
                expires_in=expires_in,
            )
            rewritten_lines.append(resource_url)
            resource_count += 1

        if resource_count == 0:
            raise InvalidHLSPlaylistException(playlist_path)
        return "\n".join(rewritten_lines) + "\n"

    async def list_videos(
        self,
        current_user: User | None,
        page: int,
        page_size: int,
        search: str | None,
        status: VideoStatus | None,
        visibility: VideoVisibility | None,
        owner_id: UUID | None,
        search_mode: Literal["keyword", "hybrid"] = "keyword",
    ) -> Page[Video]:
        conditions = [Video.deleted_at.is_(None)]

        if current_user is None:
            conditions.extend(
                [
                    Video.visibility == VideoVisibility.PUBLIC,
                    Video.status == VideoStatus.PUBLISHED,
                ]
            )
        else:
            conditions.append(
                or_(
                    and_(
                        Video.visibility == VideoVisibility.PUBLIC,
                        Video.status == VideoStatus.PUBLISHED,
                    ),
                    Video.owner_id == current_user.id,
                )
            )

        if owner_id is not None:
            if current_user is None or owner_id != current_user.id:
                raise VideoForbiddenException()
            conditions.append(Video.owner_id == owner_id)

        if status is not None:
            conditions.append(Video.status == status)

        if visibility is not None:
            conditions.append(Video.visibility == visibility)

        if search is not None and search.strip():
            search_pattern = f"%{search.strip()}%"
            keyword_match = or_(
                Video.caption.ilike(search_pattern),
                Video.description.ilike(search_pattern),
            )

            if search_mode == "hybrid":
                query_embedding = await self.embedding_service.encode_query(
                    search.strip()
                )
                if query_embedding is not None:
                    return await self.video_repo.get_with_hybrid_search(
                        page=page,
                        page_size=page_size,
                        conditions=conditions,
                        search_pattern=search_pattern,
                        query_embedding=query_embedding,
                        max_cosine_distance=settings.embedding_max_cosine_distance,
                    )

            conditions.append(keyword_match)

        return await self.video_repo.get_with_pagination(
            page=page,
            page_size=page_size,
            order_by=[Video.created_at.desc(), Video.id.desc()],
            conditions=conditions,
        )

    async def get_video(self, video_id: UUID, current_user: User | None) -> Video:
        video = await self.video_repo.get_by_id(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()

        self._ensure_video_is_visible(video, current_user)
        return video

    async def get_ai_moderations(
        self,
        video_id: UUID,
        owner_id: UUID,
    ) -> list[AIModeration]:
        await self._get_owned_video(video_id, owner_id)
        results = await self.ai_moderation_repo.get_by_video_with_evidences(video_id)
        latest_by_category: dict[str, AIModeration] = {}
        for item in results:
            if item.category not in latest_by_category:
                latest_by_category[item.category] = item
        return list(latest_by_category.values())

    async def track_video_view(
        self,
        video_id: UUID,
        user: User,
        payload: VideoViewCreateRequest,
    ) -> tuple[bool, bool]:
        video = await self.get_video(video_id, user)
        if (
            video.status != VideoStatus.PUBLISHED
            or video.video_duration_ms is None
            or video.video_duration_ms <= 0
        ):
            raise VideoPlaybackNotReadyException()
        if video.owner_id == user.id:
            return False, False
        qualified_view = payload.watch_time >= video.video_duration_ms * 0.3
        if self.tracking_service is None:
            return False, qualified_view

        accepted = await self.tracking_service.record_event(
            user_id=user.id,
            video_id=video.id,
            action_type=VideoTrackingActionType.VIEW,
            watch_time=payload.watch_time,
            replay_count=payload.replay_count,
            qualified_view=qualified_view,
            event_id=payload.event_id,
        )
        return accepted, qualified_view

    async def update_video(
        self,
        video_id: UUID,
        owner_id: UUID,
        payload: VideoUpdateRequest,
    ) -> Video:
        video = await self._get_owned_video(video_id, owner_id)
        update_data = payload.model_dump(exclude_unset=True)
        if any(
            field in update_data and update_data[field] is None
            for field in ("visibility", "allow_comments")
        ):
            raise InvalidVideoUpdateException()

        pending_cleanup_keys: list[str] = []
        new_pending_path: str | None = None
        new_pending_ext: str | None = None
        submitted_thumbnail_update_path: str | None = None

        if "thumbnail_path" in update_data:
            thumbnail_path = update_data.pop("thumbnail_path")
            if thumbnail_path is None:
                if video.pending_thumbnail_path is not None:
                    pending_cleanup_keys.append(video.pending_thumbnail_path)
                    update_data["pending_thumbnail_path"] = None
                update_data["thumbnail_path"] = None
            else:
                if video.status != VideoStatus.PUBLISHED:
                    raise VideoThumbnailUpdateNotAllowedException()
                allowed_update_paths = self._get_allowed_thumbnail_update_paths(
                    video.id
                )
                extension = allowed_update_paths.get(thumbnail_path)
                if extension is None:
                    raise InvalidThumbnailPathException()
                size_bytes = await self.storage_service.get_file_size(thumbnail_path)
                if size_bytes is None:
                    raise ThumbnailNotFoundException()
                if size_bytes == 0:
                    raise ThumbnailUploadEmptyException()
                if size_bytes > THUMBNAIL_MAX_SIZE_BYTES:
                    raise ThumbnailTooLargeException()

                submitted_thumbnail_update_path = thumbnail_path
                new_pending_ext = extension
                new_pending_path = (
                    f"hls/{video.id}/thumb_pending_{uuid4().hex}.{extension}"
                )
                await self.storage_service.copy_file(
                    source_key=submitted_thumbnail_update_path,
                    destination_key=new_pending_path,
                )
                if video.pending_thumbnail_path is not None:
                    pending_cleanup_keys.append(video.pending_thumbnail_path)
                update_data["pending_thumbnail_path"] = new_pending_path

        if update_data or new_pending_path is not None:
            embedding_text_changed = any(
                field in update_data
                and update_data[field] != getattr(video, field)
                for field in ("caption", "description")
            )
            try:
                if update_data:
                    await self.video_repo.update(video, update_data)
                if new_pending_path is not None and new_pending_ext is not None:
                    await self.outbox_repo.create(
                        {
                            "task_name": NSFW_IMAGE_MODERATION_TASK,
                            "payload": {
                                "target_type": (
                                    ImageModerationTargetType.VIDEO_THUMBNAIL.value
                                ),
                                "target_id": str(video.id),
                                "staging_path": new_pending_path,
                                "extension": new_pending_ext,
                            },
                            "status": OutboxEventStatus.PENDING,
                        }
                    )
                if video.status == VideoStatus.PUBLISHED and embedding_text_changed:
                    await self.outbox_repo.create(
                        {
                            "task_name": VIDEO_EMBEDDING_SYNC_TASK,
                            "payload": {"video_id": str(video.id)},
                            "status": OutboxEventStatus.PENDING,
                        }
                    )
                await self.db.commit()
                await self.db.refresh(video)
                await self._sync_feed_index(video.id)
            except Exception:
                await self.db.rollback()
                if new_pending_path is not None:
                    try:
                        await self.storage_service.delete_file(new_pending_path)
                    except StorageError:
                        logger.warning(
                            "Không thể xóa thumbnail pending sau rollback của video %s: %s",
                            video.id,
                            new_pending_path,
                            exc_info=True,
                        )
                raise

            if submitted_thumbnail_update_path is not None:
                pending_cleanup_keys.append(submitted_thumbnail_update_path)
            for key in pending_cleanup_keys:
                try:
                    await self.storage_service.delete_file(key)
                except StorageError:
                    logger.warning(
                        "Không thể xóa thumbnail tạm của video %s: %s",
                        video.id,
                        key,
                        exc_info=True,
                    )

        return video

    async def get_video_labels(
        self,
        video_id: UUID,
        current_user: User | None,
    ) -> list[Label]:
        video = await self.get_video(video_id=video_id, current_user=current_user)
        return await self.video_label_repo.get_labels_by_video_id(video.id)

    async def update_video_labels(
        self,
        video_id: UUID,
        owner_id: UUID,
        label_ids: list[UUID],
    ) -> list[Label]:
        video = await self._get_owned_video_for_update(video_id, owner_id)
        unique_label_ids = list(dict.fromkeys(label_ids))
        labels = await self.label_repo.get_by_ids(unique_label_ids)

        if len(labels) != len(unique_label_ids):
            raise LabelNotFoundException()

        labels_by_id = {label.id: label for label in labels}

        try:
            await self.video_label_repo.delete_by_video_id(video.id)
            await self.video_label_repo.create_many(video.id, unique_label_ids)
            if video.status == VideoStatus.PUBLISHED:
                await self.outbox_repo.create(
                    {
                        "task_name": VIDEO_EMBEDDING_SYNC_TASK,
                        "payload": {"video_id": str(video.id)},
                        "status": OutboxEventStatus.PENDING,
                    }
                )
            await self.db.commit()
            await self._sync_feed_index(video_id)
        except Exception:
            await self.db.rollback()
            raise

        return [labels_by_id[label_id] for label_id in unique_label_ids]

    async def like_video(self, video_id: UUID, user: User) -> None:
        video = await self._get_visible_video_for_update(video_id, user)
        tracking_video_id = video.id
        tracking_user_id = user.id
        conditions = [
            self.video_like_repo.model.video_id == video.id,
            self.video_like_repo.model.user_id == user.id,
        ]

        if await self.video_like_repo.exists(conditions):
            await self.db.commit()
            return

        video_owner_id = video.owner_id
        video_caption = video.caption
        try:
            await self.video_like_repo.create(
                {
                    "video_id": video.id,
                    "user_id": user.id,
                }
            )
            video.like_count += 1
            await self.notification_service.upsert_video_like_notification(
                video_id=video.id,
                owner_id=video_owner_id,
                liker_id=user.id,
                liker_display_name=user.display_name,
                video_caption=video_caption,
            )
            await self.db.commit()
        except IntegrityError:
            await self.db.rollback()
            if await self.video_like_repo.exists(conditions):
                return
            raise
        except Exception:
            await self.db.rollback()
            raise

        if video_owner_id != tracking_user_id:
            await self.notification_service.sync_user_cache(video_owner_id)

        if self.tracking_service is not None and video_owner_id != tracking_user_id:
            await self.tracking_service.record_event(
                user_id=tracking_user_id,
                video_id=tracking_video_id,
                action_type=VideoTrackingActionType.LIKE,
            )

    async def unlike_video(self, video_id: UUID, user: User) -> None:
        video = await self._get_visible_video_for_update(video_id, user)
        video_like = await self.video_like_repo.get_by_video_and_user(
            video_id=video.id,
            user_id=user.id,
        )

        try:
            if video_like is not None:
                await self.video_like_repo.delete(video_like)
                video.like_count = max(0, video.like_count - 1)

            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

    async def bookmark_video(self, video_id: UUID, user: User) -> None:
        video = await self._get_visible_video_for_update(video_id, user)
        bookmark = await self.video_bookmark_repo.get_by_video_and_user(
            video_id=video.id,
            user_id=user.id,
        )

        try:
            if bookmark is None:
                await self.video_bookmark_repo.create(
                    {
                        "video_id": video.id,
                        "user_id": user.id,
                    }
                )

            await self.db.commit()
        except IntegrityError:
            await self.db.rollback()
            if await self.video_bookmark_repo.exists(
                [
                    self.video_bookmark_repo.model.video_id == video.id,
                    self.video_bookmark_repo.model.user_id == user.id,
                ]
            ):
                return
            raise
        except Exception:
            await self.db.rollback()
            raise

    async def unbookmark_video(self, video_id: UUID, user: User) -> None:
        video = await self._get_visible_video_for_update(video_id, user)
        bookmark = await self.video_bookmark_repo.get_by_video_and_user(
            video_id=video.id,
            user_id=user.id,
        )

        try:
            if bookmark is not None:
                await self.video_bookmark_repo.delete(bookmark)

            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

    async def create_comment_report(
        self,
        comment_id: UUID,
        reporter: User,
        payload: VideoCommentReportCreateRequest,
    ) -> VideoCommentReport:
        comment = await self.video_comment_repo.get_by_id(comment_id)
        if comment is None or comment.deleted_at is not None:
            raise VideoCommentNotFoundException()

        await self._get_visible_video_for_update(comment.video_id, reporter)
        comment = await self.video_comment_repo.get_by_id_for_update(comment_id)
        if comment is None or comment.deleted_at is not None:
            raise VideoCommentNotFoundException()
        if comment.author_id == reporter.id:
            raise VideoForbiddenException()

        existing_report = (
            await self.video_comment_report_repo.get_by_comment_and_reporter(
                comment_id=comment.id,
                reporter_id=reporter.id,
            )
        )
        if existing_report is not None:
            raise VideoCommentReportAlreadyExistsException()

        try:
            report = await self.video_comment_report_repo.create(
                {
                    "comment_id": comment.id,
                    "reporter_id": reporter.id,
                    "violation_type": payload.violation_type,
                    "detail": payload.detail,
                    "status": ReportStatus.OPEN,
                }
            )
            await self.db.commit()
            await self.db.refresh(report)
            return report
        except IntegrityError:
            await self.db.rollback()
            if await self.video_comment_report_repo.exists(
                [
                    VideoCommentReport.comment_id == comment.id,
                    VideoCommentReport.reporter_id == reporter.id,
                ]
            ):
                raise VideoCommentReportAlreadyExistsException() from None
            raise
        except Exception:
            await self.db.rollback()
            raise

    async def create_video_report(
        self,
        video_id: UUID,
        reporter: User,
        payload: VideoReportCreateRequest,
    ) -> VideoReport:
        video = await self._get_visible_video_for_update(video_id, reporter)
        if video.owner_id == reporter.id:
            raise VideoForbiddenException()

        existing_report = await self.video_report_repo.get_by_video_and_reporter(
            video_id=video.id,
            reporter_id=reporter.id,
        )
        if existing_report is not None:
            raise VideoReportAlreadyExistsException()

        try:
            report = await self.video_report_repo.create(
                {
                    "video_id": video.id,
                    "reporter_id": reporter.id,
                    "violation_type": payload.violation_type,
                    "detail": payload.detail,
                    "status": ReportStatus.OPEN,
                }
            )
            await self.db.commit()
            await self.db.refresh(report)
            return report
        except IntegrityError:
            await self.db.rollback()
            if await self.video_report_repo.exists(
                [
                    self.video_report_repo.model.video_id == video.id,
                    self.video_report_repo.model.reporter_id == reporter.id,
                ]
            ):
                raise VideoReportAlreadyExistsException() from None
            raise
        except Exception:
            await self.db.rollback()
            raise

    async def create_video_appeal(
        self,
        video_id: UUID,
        owner_id: UUID,
        payload: VideoAppealCreateRequest,
    ) -> VideoAppeal:
        video = await self._get_owned_video_for_update(video_id, owner_id)
        if video.status != VideoStatus.REJECTED:
            raise VideoAppealNotAllowedException()

        has_open_appeal = await self.video_appeal_repo.exists(
            [
                VideoAppeal.video_id == video.id,
                VideoAppeal.status == AppealStatus.OPEN,
            ]
        )
        if has_open_appeal:
            raise VideoAppealAlreadyOpenException()

        try:
            appeal = await self.video_appeal_repo.create(
                {
                    "video_id": video.id,
                    "appellant_id": owner_id,
                    "detail": payload.detail,
                    "status": AppealStatus.OPEN,
                }
            )
            await self.db.commit()
            await self.db.refresh(appeal)
            return appeal
        except Exception:
            await self.db.rollback()
            raise

    async def delete_video(self, video_id: UUID, owner_id: UUID) -> None:
        video = await self._get_owned_video(video_id, owner_id)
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

        video.deleted_at = datetime.now(timezone.utc)
        await self.db.commit()
        if self.feed_index_service is not None:
            await self.feed_index_service.remove_video(video_id)


    async def get_video_comments(
        self,
        video_id: UUID,
        current_user: User | None,
        page: int,
        page_size: int,
    ) -> Page[VideoComment]:
        await self.get_video(video_id, current_user)
        return await self.video_comment_repo.get_with_pagination(
            page=page,
            page_size=page_size,
            order_by=[VideoComment.created_at.desc(), VideoComment.id.desc()],
            conditions=[
                VideoComment.video_id == video_id,
                VideoComment.parent_id.is_(None),
                VideoComment.deleted_at.is_(None),
            ],
        )

    async def create_video_comment(
        self,
        video_id: UUID,
        author: User,
        payload: VideoCommentCreateRequest,
    ) -> VideoComment:
        await self._ensure_user_can_post(author)
        video = await self._get_visible_video_for_update(video_id, author)
        tracking_video_id = video.id
        tracking_user_id = author.id
        if not video.allow_comments:
            raise VideoCommentsDisabledException()

        parent: VideoComment | None = None
        if payload.parent_id is not None:
            parent = await self.video_comment_repo.get_by_id_for_update(
                payload.parent_id
            )
            if parent is None or parent.deleted_at is not None:
                raise VideoCommentNotFoundException()
            if parent.video_id != video.id or parent.parent_id is not None:
                raise InvalidCommentParentException()

        notify_user_ids: set[UUID] = set()
        video_owner_id = video.owner_id
        video_caption = video.caption
        parent_author_id = parent.author_id if parent is not None else None
        comment_preview = payload.content[:80]

        try:
            comment = await self.video_comment_repo.create(
                {
                    "video_id": video.id,
                    "author_id": author.id,
                    "parent_id": payload.parent_id,
                    "content": payload.content,
                }
            )
            video.comment_count += 1
            if parent is not None:
                parent.reply_count += 1
                if parent_author_id is not None and parent_author_id != author.id:
                    await self.notification_service.create_notification(
                        recipient_id=parent_author_id,
                        category=NotificationCategory.SOCIAL,
                        notification_type=NotificationType.COMMENT_REPLIED,
                        title="Có phản hồi bình luận mới",
                        message=(
                            f"{author.display_name} đã trả lời bình luận của bạn: "
                            f'"{comment_preview}"'
                        ),
                        actor_id=author.id,
                        video_id=video.id,
                        comment_id=comment.id,
                        payload={"comment_preview": comment_preview},
                    )
                    notify_user_ids.add(parent_author_id)

            if video_owner_id != author.id and video_owner_id != parent_author_id:
                await self.notification_service.create_notification(
                    recipient_id=video_owner_id,
                    category=NotificationCategory.SOCIAL,
                    notification_type=NotificationType.VIDEO_COMMENTED,
                    title="Bình luận mới trên video",
                    message=(
                        f"{author.display_name} đã bình luận trên video của bạn: "
                        f'"{comment_preview}"'
                    ),
                    actor_id=author.id,
                    video_id=video.id,
                    comment_id=comment.id,
                    payload={
                        "comment_preview": comment_preview,
                        **(
                            {"video_caption": video_caption[:120]}
                            if video_caption
                            else {}
                        ),
                    },
                )
                notify_user_ids.add(video_owner_id)

            await self.db.commit()
            await self.db.refresh(comment)
        except Exception:
            await self.db.rollback()
            raise

        for recipient_id in notify_user_ids:
            await self.notification_service.sync_user_cache(recipient_id)

        if self.tracking_service is not None and video_owner_id != tracking_user_id:
            await self.tracking_service.record_event(
                user_id=tracking_user_id,
                video_id=tracking_video_id,
                action_type=VideoTrackingActionType.COMMENT,
            )
        return comment

    async def get_comment_replies(
        self,
        comment_id: UUID,
        current_user: User | None,
        page: int,
        page_size: int,
    ) -> Page[VideoComment]:
        comment = await self.video_comment_repo.get_by_id(comment_id)
        if comment is None or comment.deleted_at is not None:
            raise VideoCommentNotFoundException()
        if comment.parent_id is not None:
            raise InvalidCommentParentException()

        await self.get_video(comment.video_id, current_user)
        return await self.video_comment_repo.get_with_pagination(
            page=page,
            page_size=page_size,
            order_by=[VideoComment.created_at.desc(), VideoComment.id.desc()],
            conditions=[
                VideoComment.parent_id == comment.id,
                VideoComment.deleted_at.is_(None),
            ],
        )

    async def update_video_comment(
        self,
        comment_id: UUID,
        author: User,
        payload: VideoCommentUpdateRequest,
    ) -> VideoComment:
        comment = await self.video_comment_repo.get_by_id(comment_id)
        if comment is None or comment.deleted_at is not None:
            raise VideoCommentNotFoundException()

        video = await self.video_repo.get_by_id_for_update(comment.video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()

        comment = await self.video_comment_repo.get_by_id_for_update(comment_id)
        if comment is None or comment.deleted_at is not None:
            raise VideoCommentNotFoundException()
        if comment.author_id != author.id:
            raise VideoForbiddenException()

        try:
            comment.content = payload.content
            await self.db.commit()
            await self.db.refresh(comment)
            return comment
        except Exception:
            await self.db.rollback()
            raise

    async def delete_video_comment(
        self,
        comment_id: UUID,
        current_user: User,
    ) -> None:
        comment = await self.video_comment_repo.get_by_id(comment_id)
        if comment is None or comment.deleted_at is not None:
            raise VideoCommentNotFoundException()

        video = await self.video_repo.get_by_id_for_update(comment.video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()

        comment = await self.video_comment_repo.get_by_id_for_update(comment_id)
        if comment is None or comment.deleted_at is not None:
            raise VideoCommentNotFoundException()
        if (
            comment.author_id != current_user.id
            and current_user.role != UserRole.ADMIN
        ):
            raise VideoForbiddenException()

        notify_author_id = (
            comment.author_id
            if comment.author_id != current_user.id
            else None
        )
        comment_preview = comment.content[:80]
        try:
            deleted_at = datetime.now(timezone.utc)
            deleted_count = 1
            comment_ids = [comment.id]

            if comment.parent_id is None:
                replies = await self.video_comment_repo.get_active_replies_for_update(
                    comment.id
                )
                for reply in replies:
                    reply.deleted_at = deleted_at
                    comment_ids.append(reply.id)
                deleted_count += len(replies)
                comment.reply_count = 0
            else:
                parent = await self.video_comment_repo.get_by_id_for_update(
                    comment.parent_id
                )
                if parent is not None and parent.deleted_at is None:
                    parent.reply_count = max(0, parent.reply_count - 1)

            if notify_author_id is not None:
                await self.notification_service.create_notification(
                    recipient_id=notify_author_id,
                    category=NotificationCategory.MODERATION_AND_VIOLATION,
                    notification_type=NotificationType.COMMENT_REMOVED,
                    title="Bình luận của bạn đã bị xóa",
                    message=(
                        "Một bình luận của bạn đã bị quản trị viên gỡ bỏ do "
                        "vi phạm quy định."
                    ),
                    video_id=video.id,
                    comment_id=comment.id,
                    payload={"comment_preview": comment_preview},
                )

            comment.deleted_at = deleted_at
            video.comment_count = max(0, video.comment_count - deleted_count)
            await self.video_comment_report_repo.resolve_open_reports(comment_ids)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        if notify_author_id is not None:
            await self.notification_service.sync_user_cache(notify_author_id)

    async def like_video_comment(
        self,
        comment_id: UUID,
        user: User,
    ) -> None:
        comment = await self.video_comment_repo.get_by_id(comment_id)
        if comment is None or comment.deleted_at is not None:
            raise VideoCommentNotFoundException()

        video = await self.video_repo.get_by_id_for_update(comment.video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()
        self._ensure_video_is_visible(video, user)

        comment = await self.video_comment_repo.get_by_id_for_update(comment_id)
        if comment is None or comment.deleted_at is not None:
            raise VideoCommentNotFoundException()

        existing_like = await self.video_comment_like_repo.get_by_comment_and_author(
            comment_id=comment.id,
            author_id=user.id,
        )
        if existing_like is not None:
            await self.db.commit()
            return

        comment_author_id = comment.author_id
        comment_content = comment.content
        try:
            await self.video_comment_like_repo.create(
                {
                    "comment_id": comment.id,
                    "author_id": user.id,
                }
            )
            comment.like_count += 1
            await self.notification_service.upsert_comment_like_notification(
                video_id=video.id,
                comment_id=comment.id,
                comment_author_id=comment_author_id,
                liker_id=user.id,
                liker_display_name=user.display_name,
                comment_content=comment_content,
            )
            await self.db.commit()
        except IntegrityError:
            await self.db.rollback()
            if await self.video_comment_like_repo.exists(
                [
                    self.video_comment_like_repo.model.comment_id == comment_id,
                    self.video_comment_like_repo.model.author_id == user.id,
                ]
            ):
                return
            raise
        except Exception:
            await self.db.rollback()
            raise

        if comment_author_id != user.id:
            await self.notification_service.sync_user_cache(comment_author_id)

    async def unlike_video_comment(
        self,
        comment_id: UUID,
        user: User,
    ) -> None:
        comment = await self.video_comment_repo.get_by_id(comment_id)
        if comment is None or comment.deleted_at is not None:
            raise VideoCommentNotFoundException()

        video = await self.video_repo.get_by_id_for_update(comment.video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()
        self._ensure_video_is_visible(video, user)

        comment = await self.video_comment_repo.get_by_id_for_update(comment_id)
        if comment is None or comment.deleted_at is not None:
            raise VideoCommentNotFoundException()

        try:
            existing_like = await self.video_comment_like_repo.get_by_comment_and_author(
                comment_id=comment.id,
                author_id=user.id,
            )
            if existing_like is not None:
                await self.video_comment_like_repo.delete(existing_like)
                comment.like_count = max(0, comment.like_count - 1)

            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

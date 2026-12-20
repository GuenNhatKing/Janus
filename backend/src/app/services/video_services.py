from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import JobName, JobStatus, VideoStatus, VideoVisibility
from app.core.exceptions import (
    InvalidThumbnailPathException,
    InvalidVideoUpdateException,
    StorageError,
    ThumbnailNotFoundException,
    UploadingJobNotFoundException,
    VideoForbiddenException,
    VideoNotFoundException,
    VideoUploadNotCompletedException,
)
from app.core.messages import VideoMessage
from app.models.user import User
from app.models.video import Video
from app.models.video_job import VideoJob
from app.repositories.base import Page
from app.repositories.video import VideoRepository
from app.repositories.video_job import VideoJobRepository
from app.schemas.video import (
    ThumbnailUploadResponse,
    VideoCreateRequest,
    VideoUpdateRequest,
    VideoUploadCompleteResponse,
    VideoUploadResponse,
)
from app.services.storage_services import StorageService

PRESIGNED_URL_EXPIRES_IN = 600
THUMBNAIL_CONTENT_TYPE = "image/jpeg"


class VideoService:
    def __init__(self, db: AsyncSession, storage_service: StorageService) -> None:
        self.db = db
        self.storage_service = storage_service
        self.video_repo = VideoRepository(db)
        self.video_job_repo = VideoJobRepository(db)

    @staticmethod
    def _get_source_path(video_id: UUID) -> str:
        return f"raw/{video_id}/source.mp4"

    @staticmethod
    def _get_thumbnail_path(video_id: UUID) -> str:
        return f"hls/{video_id}/thumb.jpg"

    async def _get_owned_video(self, video_id: UUID, owner_id: UUID) -> Video:
        video = await self.video_repo.get_by_id(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()
        if video.owner_id != owner_id:
            raise VideoForbiddenException()
        return video

    async def create_video(
        self,
        owner: User,
        payload: VideoCreateRequest,
    ) -> VideoUploadResponse:
        video_id = uuid4()
        storage_path = self._get_source_path(video_id)

        try:
            video = await self.video_repo.create(
                {
                    "id": video_id,
                    "owner_id": owner.id,
                    "storage_path": storage_path,
                    "mime_type": payload.mime_type,
                    "size_bytes": payload.size_bytes,
                    "caption": payload.caption,
                    "description": payload.description,
                    "visibility": payload.visibility,
                    "allow_comments": payload.allow_comments,
                    "status": VideoStatus.PROCESSING,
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
                content_type=payload.mime_type,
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

    async def complete_upload(
        self,
        video_id: UUID,
        owner_id: UUID,
    ) -> VideoUploadCompleteResponse:
        video = await self._get_owned_video(video_id, owner_id)
        upload_job = await self.video_job_repo.get_latest_by_video_and_job_name(
            video_id=video.id,
            job_name=JobName.UPLOADING,
        )
        if upload_job is None:
            raise UploadingJobNotFoundException()

        if not await self.storage_service.file_exists(video.storage_path):
            raise VideoUploadNotCompletedException()

        try:
            if upload_job.status != JobStatus.SUCCEEDED:
                upload_job.status = JobStatus.SUCCEEDED
                upload_job.completed_at = datetime.now(timezone.utc)
                upload_job.error_message = None

            has_transcoding_job = await self.video_job_repo.exists(
                [
                    VideoJob.video_id == video.id,
                    VideoJob.job_name == JobName.TRANSCODING,
                ]
            )
            if not has_transcoding_job:
                await self.video_job_repo.create(
                    {
                        "video_id": video.id,
                        "job_name": JobName.TRANSCODING,
                        "status": JobStatus.PENDING,
                    }
                )

            video.status = VideoStatus.PROCESSING
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        return VideoUploadCompleteResponse(
            message="Upload hoàn tất, video đang chờ xử lý",
            video_status=VideoStatus.PROCESSING,
        )

    async def create_thumbnail_upload_url(
        self,
        video_id: UUID,
        owner_id: UUID,
    ) -> ThumbnailUploadResponse:
        video = await self._get_owned_video(video_id, owner_id)
        thumbnail_path = self._get_thumbnail_path(video.id)
        upload_url = await self.storage_service.generate_presigned_upload_url(
            key=thumbnail_path,
            content_type=THUMBNAIL_CONTENT_TYPE,
            expires_in=PRESIGNED_URL_EXPIRES_IN,
        )
        return ThumbnailUploadResponse(
            upload_url=upload_url,
            thumbnail_path=thumbnail_path,
            expires_in=PRESIGNED_URL_EXPIRES_IN,
        )

    async def list_videos(
        self,
        current_user: User | None,
        page: int,
        page_size: int,
        search: str | None,
        status: VideoStatus | None,
        visibility: VideoVisibility | None,
        owner_id: UUID | None,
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

    async def get_video(self, video_id: UUID, current_user: User | None) -> Video:
        video = await self.video_repo.get_by_id(video_id)
        if video is None or video.deleted_at is not None:
            raise VideoNotFoundException()

        is_owner = current_user is not None and video.owner_id == current_user.id
        is_public = (
            video.visibility == VideoVisibility.PUBLIC
            and video.status == VideoStatus.PUBLISHED
        )
        if not is_owner and not is_public:
            raise VideoNotFoundException()

        return video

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

        if "thumbnail_path" in update_data:
            thumbnail_path = update_data["thumbnail_path"]
            if thumbnail_path is not None:
                expected_path = self._get_thumbnail_path(video.id)
                if thumbnail_path != expected_path:
                    raise InvalidThumbnailPathException()
                if not await self.storage_service.file_exists(thumbnail_path):
                    raise ThumbnailNotFoundException()

        if update_data:
            try:
                await self.video_repo.update(video, update_data)
                await self.db.commit()
                await self.db.refresh(video)
            except Exception:
                await self.db.rollback()
                raise

        return video

    async def delete_video(self, video_id: UUID, owner_id: UUID) -> None:
        video = await self._get_owned_video(video_id, owner_id)
        prefixes = (f"raw/{video.id}/", f"hls/{video.id}/")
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

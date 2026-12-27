from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.enums import JobName, JobStatus, VideoStatus
from app.models.video import Video
from app.models.video_job import VideoJob
from app.repositories.base import BaseRepository, Page


class VideoJobRepository(BaseRepository[VideoJob]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, VideoJob)

    async def get_by_id_for_update(self, job_id: UUID) -> VideoJob | None:
        stmt = select(VideoJob).where(VideoJob.id == job_id).with_for_update()
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_retryable_failed_video_ids(
        self,
        job_name: JobName | None = None,
    ) -> list[UUID]:
        conditions = [
            VideoJob.status == JobStatus.FAILED,
            Video.deleted_at.is_(None),
            Video.status == VideoStatus.FAILED,
        ]
        if job_name is not None:
            conditions.append(VideoJob.job_name == job_name)
        else:
            conditions.append(VideoJob.job_name != JobName.UPLOADING)

        stmt = (
            select(VideoJob.video_id)
            .join(Video, Video.id == VideoJob.video_id)
            .where(*conditions)
            .distinct()
            .order_by(VideoJob.video_id.asc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_failed_by_video_ids_for_update(
        self,
        video_ids: Sequence[UUID],
        job_name: JobName | None = None,
    ) -> list[VideoJob]:
        if not video_ids:
            return []

        conditions = [
            VideoJob.video_id.in_(video_ids),
            VideoJob.status == JobStatus.FAILED,
        ]
        if job_name is not None:
            conditions.append(VideoJob.job_name == job_name)
        else:
            conditions.append(VideoJob.job_name != JobName.UPLOADING)

        stmt = (
            select(VideoJob)
            .where(*conditions)
            .order_by(VideoJob.id.asc())
            .with_for_update()
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_latest_by_video_and_job_name(
        self,
        video_id: UUID,
        job_name: JobName,
    ) -> VideoJob | None:
        stmt = (
            select(VideoJob)
            .where(
                VideoJob.video_id == video_id,
                VideoJob.job_name == job_name,
            )
            .order_by(VideoJob.created_at.desc())
            .limit(1)
            .with_for_update()
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_with_filters(
        self,
        page: int,
        page_size: int,
        job_name: JobName | None,
        status: JobStatus | None,
        video_id: UUID | None,
    ) -> Page[VideoJob]:
        conditions = []

        if job_name is not None:
            conditions.append(VideoJob.job_name == job_name)
        if status is not None:
            conditions.append(VideoJob.status == status)
        if video_id is not None:
            conditions.append(VideoJob.video_id == video_id)

        return await self.get_with_pagination(
            page=page,
            page_size=page_size,
            order_by=[VideoJob.created_at.desc(), VideoJob.id.desc()],
            conditions=conditions,
        )

    async def get_by_id_with_video(self, job_id: UUID) -> VideoJob | None:
        stmt = (
            select(VideoJob)
            .where(VideoJob.id == job_id)
            .options(selectinload(VideoJob.video))
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_stale_running_video_ids(
        self,
        orphan_cutoff: datetime,
    ) -> list[UUID]:
        stmt = (
            select(VideoJob.video_id)
            .where(
                VideoJob.status == JobStatus.RUNNING,
                VideoJob.job_name.in_(
                    (
                        JobName.TRANSCODING,
                        JobName.NSFW_MODERATING,
                        JobName.VIOLENCE_MODERATING,
                        JobName.AUDIO_MODERATING,
                        JobName.OCR_MODERATING,
                    )
                ),
                or_(
                    VideoJob.started_at <= orphan_cutoff,
                    and_(
                        VideoJob.started_at.is_(None),
                        VideoJob.created_at <= orphan_cutoff,
                    ),
                ),
            )
            .distinct()
            .order_by(VideoJob.video_id.asc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_running_by_video_id_for_update(
        self,
        video_id: UUID,
    ) -> list[VideoJob]:
        stmt = (
            select(VideoJob)
            .where(
                VideoJob.video_id == video_id,
                VideoJob.status == JobStatus.RUNNING,
                VideoJob.job_name.in_(
                    (
                        JobName.TRANSCODING,
                        JobName.NSFW_MODERATING,
                        JobName.VIOLENCE_MODERATING,
                        JobName.AUDIO_MODERATING,
                        JobName.OCR_MODERATING,
                    )
                ),
            )
            .order_by(VideoJob.id.asc())
            .with_for_update()
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

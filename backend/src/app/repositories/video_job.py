from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.enums import JobName, JobStatus
from app.models.video_job import VideoJob
from app.repositories.base import BaseRepository, Page


class VideoJobRepository(BaseRepository[VideoJob]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, VideoJob)

    async def get_by_id_for_update(self, job_id: UUID) -> VideoJob | None:
        stmt = select(VideoJob).where(VideoJob.id == job_id).with_for_update()
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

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

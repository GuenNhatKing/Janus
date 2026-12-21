from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import JobName
from app.models.video_job import VideoJob
from app.repositories.base import BaseRepository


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

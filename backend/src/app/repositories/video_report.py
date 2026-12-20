from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.video_report import VideoReport
from app.repositories.base import BaseRepository


class VideoReportRepository(BaseRepository[VideoReport]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, VideoReport)

    async def get_by_video_and_reporter(
        self,
        video_id: UUID,
        reporter_id: UUID,
    ) -> VideoReport | None:
        stmt = select(VideoReport).where(
            VideoReport.video_id == video_id,
            VideoReport.reporter_id == reporter_id,
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

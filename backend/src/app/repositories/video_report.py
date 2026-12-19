from sqlalchemy.ext.asyncio import AsyncSession

from app.models.video_report import VideoReport
from app.repositories.base import BaseRepository


class VideoReportRepository(BaseRepository[VideoReport]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, VideoReport)

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.video_job import VideoJob
from app.repositories.base import BaseRepository


class VideoJobRepository(BaseRepository[VideoJob]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, VideoJob)

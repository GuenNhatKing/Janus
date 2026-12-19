from sqlalchemy.ext.asyncio import AsyncSession

from app.models.video_appeal import VideoAppeal
from app.repositories.base import BaseRepository


class VideoAppealRepository(BaseRepository[VideoAppeal]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, VideoAppeal)

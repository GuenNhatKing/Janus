from sqlalchemy.ext.asyncio import AsyncSession

from app.models.video_label import VideoLabel
from app.repositories.base import BaseRepository


class VideoLabelRepository(BaseRepository[VideoLabel]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, VideoLabel)

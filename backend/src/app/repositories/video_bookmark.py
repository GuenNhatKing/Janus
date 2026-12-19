from sqlalchemy.ext.asyncio import AsyncSession

from app.models.video_bookmark import VideoBookmark
from app.repositories.base import BaseRepository


class VideoBookmarkRepository(BaseRepository[VideoBookmark]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, VideoBookmark)

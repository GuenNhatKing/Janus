from sqlalchemy.ext.asyncio import AsyncSession

from app.models.video_like import VideoLike
from app.repositories.base import BaseRepository


class VideoLikeRepository(BaseRepository[VideoLike]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, VideoLike)

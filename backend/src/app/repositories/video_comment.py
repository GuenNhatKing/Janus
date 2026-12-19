from sqlalchemy.ext.asyncio import AsyncSession

from app.models.video_comment import VideoComment
from app.repositories.base import BaseRepository


class VideoCommentRepository(BaseRepository[VideoComment]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, VideoComment)

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.video_comment_like import VideoCommentLike
from app.repositories.base import BaseRepository


class VideoCommentLikeRepository(BaseRepository[VideoCommentLike]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, VideoCommentLike)

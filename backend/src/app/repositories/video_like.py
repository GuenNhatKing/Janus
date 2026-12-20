from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.video_like import VideoLike
from app.repositories.base import BaseRepository


class VideoLikeRepository(BaseRepository[VideoLike]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, VideoLike)

    async def get_by_video_and_user(
        self,
        video_id: UUID,
        user_id: UUID,
    ) -> VideoLike | None:
        stmt = select(VideoLike).where(
            VideoLike.video_id == video_id,
            VideoLike.user_id == user_id,
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

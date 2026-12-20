from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.video_bookmark import VideoBookmark
from app.repositories.base import BaseRepository


class VideoBookmarkRepository(BaseRepository[VideoBookmark]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, VideoBookmark)

    async def get_by_video_and_user(
        self,
        video_id: UUID,
        user_id: UUID,
    ) -> VideoBookmark | None:
        stmt = select(VideoBookmark).where(
            VideoBookmark.video_id == video_id,
            VideoBookmark.user_id == user_id,
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

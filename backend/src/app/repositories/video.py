from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.video import Video
from app.repositories.base import BaseRepository


class VideoRepository(BaseRepository[Video]):
    def __init__(self, db: AsyncSession):
        super().__init__(db, Video)

    async def get_by_id_for_update(self, video_id: UUID) -> Video | None:
        stmt = select(Video).where(Video.id == video_id).with_for_update()
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

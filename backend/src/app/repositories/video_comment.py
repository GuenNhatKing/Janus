from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.video_comment import VideoComment
from app.repositories.base import BaseRepository


class VideoCommentRepository(BaseRepository[VideoComment]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, VideoComment)

    async def get_by_id_for_update(self, comment_id: UUID) -> VideoComment | None:
        stmt = select(VideoComment).where(
            VideoComment.id == comment_id
        ).with_for_update()
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_active_replies_for_update(
        self,
        parent_id: UUID,
    ) -> list[VideoComment]:
        stmt = select(VideoComment).where(
            VideoComment.parent_id == parent_id,
            VideoComment.deleted_at.is_(None),
        ).with_for_update()
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

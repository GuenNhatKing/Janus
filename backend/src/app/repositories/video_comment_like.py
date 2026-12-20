from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.video_comment_like import VideoCommentLike
from app.repositories.base import BaseRepository


class VideoCommentLikeRepository(BaseRepository[VideoCommentLike]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, VideoCommentLike)

    async def get_by_comment_and_author(
        self,
        comment_id: UUID,
        author_id: UUID,
    ) -> VideoCommentLike | None:
        stmt = select(VideoCommentLike).where(
            VideoCommentLike.comment_id == comment_id,
            VideoCommentLike.author_id == author_id,
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.video import Video
from app.models.video_bookmark import VideoBookmark
from app.repositories.base import BaseRepository, Page


class VideoBookmarkRepository(BaseRepository[VideoBookmark]):
    def __init__(self, db: AsyncSession) -> None:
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

    async def get_videos_by_user(
        self,
        user_id: UUID,
        page: int,
        page_size: int,
        conditions: Sequence[ColumnElement[bool]],
    ) -> Page[Video]:
        filters = [VideoBookmark.user_id == user_id, *conditions]
        total_stmt = (
            select(func.count(Video.id))
            .select_from(Video)
            .join(VideoBookmark, VideoBookmark.video_id == Video.id)
            .where(*filters)
        )
        total = (await self.db.execute(total_stmt)).scalar_one()

        items_stmt = (
            select(Video)
            .join(VideoBookmark, VideoBookmark.video_id == Video.id)
            .where(*filters)
            .order_by(VideoBookmark.created_at.desc(), Video.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self.db.execute(items_stmt)).scalars().all())

        return Page(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=(total + page_size - 1) // page_size,
        )

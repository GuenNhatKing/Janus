from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.enums import AppealStatus
from app.models.video import Video
from app.models.video_appeal import VideoAppeal
from app.repositories.base import BaseRepository, Page


class VideoAppealRepository(BaseRepository[VideoAppeal]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, VideoAppeal)

    async def get_by_id_for_update(self, appeal_id: UUID) -> VideoAppeal | None:
        stmt = (
            select(VideoAppeal)
            .where(VideoAppeal.id == appeal_id)
            .with_for_update()
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_for_moderation(self, appeal_id: UUID) -> VideoAppeal | None:
        stmt = (
            select(VideoAppeal)
            .options(
                selectinload(VideoAppeal.appellant),
                selectinload(VideoAppeal.moderator),
                selectinload(VideoAppeal.video).selectinload(Video.owner),
            )
            .where(VideoAppeal.id == appeal_id)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_moderation_appeals(
        self,
        page: int,
        page_size: int,
        appeal_status: AppealStatus,
        video_id: UUID | None,
        appellant_id: UUID | None,
        moderator_id: UUID | None,
    ) -> Page[VideoAppeal]:
        conditions = [VideoAppeal.status == appeal_status]

        if video_id is not None:
            conditions.append(VideoAppeal.video_id == video_id)

        if appellant_id is not None:
            conditions.append(VideoAppeal.appellant_id == appellant_id)

        if moderator_id is not None:
            conditions.append(VideoAppeal.moderator_id == moderator_id)

        total_stmt = select(func.count(VideoAppeal.id)).where(*conditions)
        total = (await self.db.execute(total_stmt)).scalar_one()
        total_pages = (total + page_size - 1) // page_size
        offset = (page - 1) * page_size

        items_stmt = (
            select(VideoAppeal)
            .options(
                selectinload(VideoAppeal.appellant),
                selectinload(VideoAppeal.moderator),
                selectinload(VideoAppeal.video).selectinload(Video.owner),
            )
            .where(*conditions)
            .order_by(VideoAppeal.created_at.desc(), VideoAppeal.id.desc())
            .offset(offset)
            .limit(page_size)
        )
        items = list((await self.db.execute(items_stmt)).scalars().all())

        return Page(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

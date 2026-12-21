from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.moderation_review import ModerationReview
from app.repositories.base import BaseRepository, Page


class ModerationReviewRepository(BaseRepository[ModerationReview]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, ModerationReview)

    async def get_with_moderator(
        self,
        review_id: UUID,
    ) -> ModerationReview | None:
        stmt = (
            select(ModerationReview)
            .options(selectinload(ModerationReview.moderator))
            .where(ModerationReview.id == review_id)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_video_reviews(
        self,
        video_id: UUID,
        page: int,
        page_size: int,
    ) -> Page[ModerationReview]:
        conditions = [ModerationReview.video_id == video_id]
        total_stmt = (
            select(func.count())
            .select_from(ModerationReview)
            .where(*conditions)
        )
        total = (await self.db.execute(total_stmt)).scalar_one()
        total_pages = (total + page_size - 1) // page_size
        offset = (page - 1) * page_size

        items_stmt = (
            select(ModerationReview)
            .options(selectinload(ModerationReview.moderator))
            .where(*conditions)
            .order_by(
                ModerationReview.created_at.desc(),
                ModerationReview.id.desc(),
            )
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

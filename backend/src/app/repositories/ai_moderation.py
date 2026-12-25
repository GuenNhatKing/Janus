from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.enums import AIModerationCategory
from app.models.ai_moderation import AIModeration
from app.repositories.base import BaseRepository


class AIModerationRepository(BaseRepository[AIModeration]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, AIModeration)

    async def get_by_video_with_evidences(
        self,
        video_id: UUID,
    ) -> list[AIModeration]:
        stmt = (
            select(AIModeration)
            .options(selectinload(AIModeration.evidences))
            .where(AIModeration.video_id == video_id)
            .order_by(
                AIModeration.category,
                AIModeration.created_at.desc(),
                AIModeration.id.desc(),
            )
        )
        result = await self.db.execute(stmt)
        moderations = list(result.scalars().all())
        for moderation in moderations:
            moderation.evidences.sort(key=lambda e: (e.start_time_ms, str(e.id)))
        return moderations

    async def get_by_video_for_update(
        self,
        video_id: UUID,
    ) -> list[AIModeration]:
        stmt = (
            select(AIModeration)
            .where(AIModeration.video_id == video_id)
            .order_by(
                AIModeration.category,
                AIModeration.model_version,
                AIModeration.id,
            )
            .with_for_update()
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_by_video_ids_for_update(
        self,
        video_ids: Sequence[UUID],
    ) -> list[AIModeration]:
        if not video_ids:
            return []

        stmt = (
            select(AIModeration)
            .where(AIModeration.video_id.in_(video_ids))
            .order_by(
                AIModeration.video_id,
                AIModeration.category,
                AIModeration.model_version,
                AIModeration.id,
            )
            .with_for_update()
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_by_video_category_version(
        self,
        video_id: UUID,
        category: AIModerationCategory,
        model_version: str,
        for_update: bool = False,
    ) -> AIModeration | None:
        stmt = select(AIModeration).where(
            AIModeration.video_id == video_id,
            AIModeration.category == category,
            AIModeration.model_version == model_version,
        )
        if for_update:
            stmt = stmt.with_for_update()
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_latest_by_video_and_category(
        self,
        video_id: UUID,
        category: AIModerationCategory,
    ) -> AIModeration | None:
        stmt = (
            select(AIModeration)
            .where(
                AIModeration.video_id == video_id,
                AIModeration.category == category,
            )
            .order_by(AIModeration.created_at.desc(), AIModeration.id.desc())
            .limit(1)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

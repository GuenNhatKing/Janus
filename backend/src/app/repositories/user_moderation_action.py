from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.enums import UserModerationActionType
from app.models.user_moderation_action import UserModerationAction
from app.repositories.base import BaseRepository, Page


class UserModerationActionRepository(BaseRepository[UserModerationAction]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, UserModerationAction)

    async def get_by_id_with_moderator(
        self,
        action_id: UUID,
    ) -> UserModerationAction | None:
        stmt = (
            select(UserModerationAction)
            .options(selectinload(UserModerationAction.moderator))
            .where(UserModerationAction.id == action_id)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_user_history(
        self,
        user_id: UUID,
        page: int,
        page_size: int,
    ) -> Page[UserModerationAction]:
        conditions = [UserModerationAction.user_id == user_id]
        total_stmt = (
            select(func.count())
            .select_from(UserModerationAction)
            .where(*conditions)
        )
        total = (await self.db.execute(total_stmt)).scalar_one()
        total_pages = (total + page_size - 1) // page_size
        items_stmt = (
            select(UserModerationAction)
            .options(selectinload(UserModerationAction.moderator))
            .where(*conditions)
            .order_by(
                UserModerationAction.created_at.desc(),
                UserModerationAction.id.desc(),
            )
            .offset((page - 1) * page_size)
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

    async def get_active_suspension_expires_at(
        self,
        user_id: UUID,
        now: datetime,
    ) -> datetime | None:
        stmt = (
            select(UserModerationAction.expires_at)
            .where(
                UserModerationAction.user_id == user_id,
                UserModerationAction.action_type == UserModerationActionType.SUSPENSION,
                UserModerationAction.expires_at.is_not(None),
                UserModerationAction.expires_at > now,
            )
            .order_by(UserModerationAction.expires_at.desc())
            .limit(1)
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

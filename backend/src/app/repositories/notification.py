from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.enums import NotificationCategory
from app.models.notification import Notification
from app.repositories.base import BaseRepository, Page


class NotificationRepository(BaseRepository[Notification]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, Notification)

    async def get_by_id_and_recipient_for_update(
        self,
        notification_id: UUID,
        recipient_id: UUID,
    ) -> Notification | None:
        stmt = (
            select(Notification)
            .options(selectinload(Notification.actor))
            .where(
                Notification.id == notification_id,
                Notification.recipient_id == recipient_id,
            )
            .with_for_update()
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_aggregation_key_for_update(
        self,
        recipient_id: UUID,
        aggregation_key: str,
    ) -> Notification | None:
        stmt = (
            select(Notification)
            .where(
                Notification.recipient_id == recipient_id,
                Notification.aggregation_key == aggregation_key,
            )
            .with_for_update()
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def count_unread(self, recipient_id: UUID) -> int:
        stmt = (
            select(func.count())
            .select_from(Notification)
            .where(
                Notification.recipient_id == recipient_id,
                Notification.is_read.is_(False),
            )
        )
        result = await self.db.execute(stmt)
        return int(result.scalar_one())

    async def get_for_recipient(
        self,
        recipient_id: UUID,
        page: int,
        page_size: int,
        is_read: bool | None = None,
        category: NotificationCategory | None = None,
    ) -> Page[Notification]:
        conditions = [Notification.recipient_id == recipient_id]
        if is_read is not None:
            conditions.append(Notification.is_read.is_(is_read))
        if category is not None:
            conditions.append(Notification.category == category)

        total = await self.count(conditions)
        total_pages = (total + page_size - 1) // page_size
        offset = (page - 1) * page_size

        stmt = (
            select(Notification)
            .options(selectinload(Notification.actor))
            .where(*conditions)
            .order_by(Notification.updated_at.desc(), Notification.id.desc())
            .offset(offset)
            .limit(page_size)
        )
        items = list((await self.db.execute(stmt)).scalars().all())

        return Page(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    async def mark_all_read(
        self,
        recipient_id: UUID,
        read_at: datetime,
    ) -> int:
        stmt = (
            update(Notification)
            .where(
                Notification.recipient_id == recipient_id,
                Notification.is_read.is_(False),
            )
            .values(is_read=True, read_at=read_at, updated_at=read_at)
        )
        result = await self.db.execute(stmt)
        await self.db.flush()
        return int(result.rowcount or 0)

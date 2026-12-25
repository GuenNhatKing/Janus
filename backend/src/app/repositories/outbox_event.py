from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import OutboxEventStatus
from app.models.outbox_event import OutboxEvent
from app.repositories.base import BaseRepository


class OutboxEventRepository(BaseRepository[OutboxEvent]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, OutboxEvent)

    async def create_many(
        self,
        items: Sequence[dict[str, Any]],
    ) -> list[OutboxEvent]:
        events = [OutboxEvent(**item) for item in items]
        if events:
            self.db.add_all(events)
            await self.db.flush()
        return events

    async def get_by_id_for_update(self, event_id: UUID) -> OutboxEvent | None:
        stmt = (
            select(OutboxEvent)
            .where(OutboxEvent.id == event_id)
            .with_for_update()
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_pending_for_update(
        self,
        limit: int = 100,
        task_names: Sequence[str] | None = None,
    ) -> list[OutboxEvent]:
        stmt = select(OutboxEvent).where(
            OutboxEvent.status == OutboxEventStatus.PENDING
        )
        if task_names is not None:
            if not task_names:
                return []
            stmt = stmt.where(OutboxEvent.task_name.in_(task_names))
        stmt = (
            stmt.order_by(OutboxEvent.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

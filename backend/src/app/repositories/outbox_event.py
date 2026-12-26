from collections.abc import Sequence
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import OutboxEventStatus
from app.models.outbox_event import OutboxEvent
from app.repositories.base import BaseRepository

if TYPE_CHECKING:
    from app.models.video_job import VideoJob

TERMINAL_OUTBOX_STATUSES: frozenset[OutboxEventStatus] = frozenset(
    {
        OutboxEventStatus.COMPLETED,
        OutboxEventStatus.FAILED,
        OutboxEventStatus.EXPIRED,
    }
)


def abort_if_job_event_inactive(
    job: "VideoJob | None",
    event: OutboxEvent | None,
) -> tuple[bool, bool]:
    if event is None or event.status in TERMINAL_OUTBOX_STATUSES:
        return True, False
    if (
        job is not None
        and job.active_outbox_event_id is not None
        and job.active_outbox_event_id != event.id
    ):
        event.status = OutboxEventStatus.EXPIRED
        event.payload = None
        return True, True
    return False, False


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

    async def expire_if_active(self, event_id: UUID | None) -> bool:
        if event_id is None:
            return False
        event = await self.get_by_id_for_update(event_id)
        if event is None or event.status in TERMINAL_OUTBOX_STATUSES:
            return False
        event.status = OutboxEventStatus.EXPIRED
        event.payload = None
        await self.db.flush()
        return True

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

from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import WorkerStatus, WorkerType
from app.models.worker_node import WorkerNode
from app.repositories.base import BaseRepository


class WorkerNodeRepository(BaseRepository[WorkerNode]):
    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, WorkerNode)

    async def get_by_instance_id(self, instance_id: str) -> WorkerNode | None:
        stmt = select(WorkerNode).where(WorkerNode.instance_id == instance_id)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def list_all(
        self,
        worker_type: WorkerType | None = None,
    ) -> list[WorkerNode]:
        stmt = select(WorkerNode)
        if worker_type is not None:
            stmt = stmt.where(WorkerNode.worker_type == worker_type)
        stmt = stmt.order_by(
            WorkerNode.worker_type.asc(),
            WorkerNode.last_heartbeat_at.desc(),
            WorkerNode.hostname.asc(),
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def delete_stale_offline(self, cutoff: datetime) -> int:
        stmt = delete(WorkerNode).where(
            WorkerNode.last_heartbeat_at < cutoff,
        )
        result = await self.db.execute(stmt)
        return int(result.rowcount or 0)

    async def delete_by_id(self, node_id: object) -> None:
        stmt = delete(WorkerNode).where(WorkerNode.id == node_id)
        await self.db.execute(stmt)

    async def mark_offline_if_exists(
        self,
        instance_id: str,
        now: datetime,
    ) -> WorkerNode | None:
        node = await self.get_by_instance_id(instance_id)
        if node is None:
            return None
        node.status = WorkerStatus.OFFLINE
        node.active_jobs_count = 0
        node.current_job_id = None
        node.last_heartbeat_at = now
        await self.db.flush()
        return node

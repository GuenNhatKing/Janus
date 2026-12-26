import asyncio
import logging
import os
import socket
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from app.core.config import settings
from app.core.db_session import AsyncSessionLocal
from app.core.enums import WorkerStatus, WorkerType
from app.models.worker_node import WorkerNode
from app.repositories.worker_node import WorkerNodeRepository

logger = logging.getLogger(__name__)

ArqHook = Callable[[dict[str, Any]], Awaitable[None]]


def _is_cron_job(job_id: str) -> bool:
    return job_id.startswith("cron:")


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def resolve_worker_node_online_state(
    node: WorkerNode,
    now: datetime,
    timeout_seconds: int,
) -> tuple[WorkerStatus, bool, datetime, datetime]:
    started_at = ensure_utc(node.started_at)
    last_hb = ensure_utc(node.last_heartbeat_at)
    is_stale = (now - last_hb).total_seconds() > timeout_seconds
    effective_status = (
        WorkerStatus.OFFLINE
        if is_stale or node.status == WorkerStatus.OFFLINE
        else node.status
    )
    is_online = effective_status != WorkerStatus.OFFLINE
    return effective_status, is_online, started_at, last_hb


def _resolve_host_identity() -> tuple[str, str]:
    raw_hostname = socket.gethostname() or "unknown"
    node_name = settings.worker_node_name.strip()
    display_hostname = (
        f"{node_name} ({raw_hostname})" if node_name else raw_hostname
    )
    return raw_hostname[:120], display_hostname[:255]


class WorkerHeartbeatTracker:
    def __init__(
        self,
        worker_type: WorkerType,
        queue_name: str,
        max_jobs: int = 1,
        interval_seconds: int | None = None,
        offline_retention_seconds: int | None = None,
    ) -> None:
        raw_hostname, display_hostname = _resolve_host_identity()
        self.worker_type = worker_type
        self.queue_name = queue_name[:120]
        self.max_jobs = max(1, max_jobs)
        self.pid = os.getpid()
        self.hostname = display_hostname
        self.instance_id = f"{worker_type.value}:{raw_hostname}:{self.pid}"[:255]
        self.interval_seconds = (
            interval_seconds
            if interval_seconds is not None
            else settings.worker_heartbeat_interval_seconds
        )
        self.offline_retention_seconds = (
            offline_retention_seconds
            if offline_retention_seconds is not None
            else settings.worker_offline_retention_seconds
        )

        self._active_job_ids: list[str] = []
        self._processed_jobs_count = 0
        self._started_at: datetime | None = None
        self._heartbeat_task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()

    @property
    def current_status(self) -> WorkerStatus:
        return WorkerStatus.BUSY if self._active_job_ids else WorkerStatus.IDLE

    @property
    def active_jobs_count(self) -> int:
        return len(self._active_job_ids)

    @property
    def current_job_id(self) -> str | None:
        if not self._active_job_ids:
            return None
        return self._active_job_ids[-1][:120]

    async def write_heartbeat(
        self,
        status: WorkerStatus | None = None,
        *,
        cleanup_stale: bool = False,
    ) -> None:
        now = datetime.now(timezone.utc)
        effective_status = status if status is not None else self.current_status
        started_at = self._started_at or now
        active_count = (
            0 if effective_status == WorkerStatus.OFFLINE else self.active_jobs_count
        )
        current_job_id = (
            None if effective_status == WorkerStatus.OFFLINE else self.current_job_id
        )

        try:
            async with self._lock:
                async with AsyncSessionLocal() as db:
                    repo = WorkerNodeRepository(db)
                    node = await repo.get_by_instance_id(self.instance_id)
                    if node is None:
                        node = WorkerNode(
                            instance_id=self.instance_id,
                            worker_type=self.worker_type,
                            hostname=self.hostname,
                            pid=self.pid,
                            queue_name=self.queue_name,
                            status=effective_status,
                            active_jobs_count=active_count,
                            max_jobs=self.max_jobs,
                            processed_jobs_count=self._processed_jobs_count,
                            current_job_id=current_job_id,
                            started_at=started_at,
                            last_heartbeat_at=now,
                        )
                        db.add(node)
                    else:
                        node.worker_type = self.worker_type
                        node.hostname = self.hostname
                        node.pid = self.pid
                        node.queue_name = self.queue_name
                        node.status = effective_status
                        node.active_jobs_count = active_count
                        node.max_jobs = self.max_jobs
                        node.processed_jobs_count = self._processed_jobs_count
                        node.current_job_id = current_job_id
                        node.started_at = started_at
                        node.last_heartbeat_at = now

                    if cleanup_stale and self.offline_retention_seconds > 0:
                        cutoff = now - timedelta(seconds=self.offline_retention_seconds)
                        await repo.delete_stale_offline(cutoff)

                    await db.commit()
        except Exception:
            logger.warning(
                "Could not update worker heartbeat for %s",
                self.instance_id,
                exc_info=True,
            )

    async def _heartbeat_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(self.interval_seconds)
                await self.write_heartbeat(cleanup_stale=True)
        except asyncio.CancelledError:
            raise

    async def startup(self) -> None:
        self._started_at = datetime.now(timezone.utc)
        self._active_job_ids.clear()
        self._processed_jobs_count = 0
        await self.write_heartbeat(WorkerStatus.IDLE, cleanup_stale=True)
        if self._heartbeat_task is None or self._heartbeat_task.done():
            self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())

    async def shutdown(self) -> None:
        task = self._heartbeat_task
        self._heartbeat_task = None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._active_job_ids.clear()
        await self.write_heartbeat(WorkerStatus.OFFLINE)

    async def on_job_start(self, ctx: dict[str, Any]) -> None:
        job_id = str(ctx.get("job_id") or "")
        if not job_id or _is_cron_job(job_id):
            return
        if job_id not in self._active_job_ids:
            self._active_job_ids.append(job_id)
        await self.write_heartbeat(WorkerStatus.BUSY)

    async def after_job_end(self, ctx: dict[str, Any]) -> None:
        job_id = str(ctx.get("job_id") or "")
        if not job_id or _is_cron_job(job_id):
            return
        if job_id in self._active_job_ids:
            self._active_job_ids.remove(job_id)
        self._processed_jobs_count += 1
        await self.write_heartbeat(self.current_status)


def build_worker_hooks(
    *,
    worker_type: WorkerType,
    queue_name: str,
    max_jobs: int = 1,
    custom_startup: ArqHook | None = None,
) -> tuple[ArqHook, ArqHook, ArqHook, ArqHook]:
    tracker = WorkerHeartbeatTracker(
        worker_type=worker_type,
        queue_name=queue_name,
        max_jobs=max_jobs,
    )

    async def on_startup(ctx: dict[str, Any]) -> None:
        await tracker.startup()
        if custom_startup is not None:
            await custom_startup(ctx)

    async def on_shutdown(ctx: dict[str, Any]) -> None:
        await tracker.shutdown()

    async def on_job_start(ctx: dict[str, Any]) -> None:
        await tracker.on_job_start(ctx)

    async def after_job_end(ctx: dict[str, Any]) -> None:
        await tracker.after_job_end(ctx)

    return on_startup, on_shutdown, on_job_start, after_job_end

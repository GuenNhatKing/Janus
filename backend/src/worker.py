import logging
from dataclasses import replace
from typing import Any
from uuid import UUID

from arq import cron
from arq.connections import ArqRedis, RedisSettings
from redis.exceptions import RedisError

from app.ai.audio.constants import (
    AUDIO_MODERATION_TASK,
    AUDIO_QUEUE_NAME,
)
from app.ai.nsfw.constants import (
    NSFW_IMAGE_MODERATION_TASK,
    NSFW_MODERATION_TASK,
    NSFW_QUEUE_NAME,
)
from app.ai.ocr.constants import (
    OCR_MODERATION_TASK,
    OCR_QUEUE_NAME,
)
from app.ai.violence.constants import (
    VIOLENCE_MODERATION_TASK,
    VIOLENCE_QUEUE_NAME,
)
from app.core.config import settings
from app.core.constants import (
    EMBEDDING_QUEUE_NAME,
    OUTBOX_QUEUE_NAME,
    VIDEO_EMBEDDING_SYNC_TASK,
    VIDEO_PROCESSING_TASK,
    VIDEO_QUEUE_NAME,
)
from app.core.db_session import AsyncSessionLocal
from app.core.enums import ImageModerationTargetType, OutboxEventStatus, WorkerType
from app.repositories.outbox_event import OutboxEventRepository
from app.services.stale_job_recovery_services import recover_stale_video_jobs
from app.services.worker_heartbeat_services import build_worker_hooks
from app.utils.gpu import gpu_backpressure_key

logger = logging.getLogger(__name__)

HEAVY_QUEUE_ROUTES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (VIDEO_QUEUE_NAME, (VIDEO_PROCESSING_TASK,)),
    (NSFW_QUEUE_NAME, (NSFW_MODERATION_TASK, NSFW_IMAGE_MODERATION_TASK)),
    (VIOLENCE_QUEUE_NAME, (VIOLENCE_MODERATION_TASK,)),
    (AUDIO_QUEUE_NAME, (AUDIO_MODERATION_TASK,)),
    (OCR_QUEUE_NAME, (OCR_MODERATION_TASK,)),
    (EMBEDDING_QUEUE_NAME, (VIDEO_EMBEDDING_SYNC_TASK,)),
)


async def _dispatch_queue_events(
    redis: ArqRedis,
    queue_name: str,
    task_names: tuple[str, ...],
    max_depth: int,
) -> None:
    if not await redis.exists(f"{queue_name}:health-check"):
        return
    if await redis.exists(gpu_backpressure_key(queue_name)):
        return

    available = max_depth - await redis.zcard(queue_name)
    if available <= 0:
        return

    async with AsyncSessionLocal() as db:
        outbox_repo = OutboxEventRepository(db)
        events = await outbox_repo.get_pending_for_update(
            limit=available,
            task_names=task_names,
        )
        if not events:
            return

        for event in events:
            payload = event.payload
            if payload is None:
                event.status = OutboxEventStatus.FAILED
                continue

            try:
                job_args: tuple[str, ...]
                if event.task_name == VIDEO_EMBEDDING_SYNC_TASK:
                    video_id = UUID(payload["video_id"])
                    job_args = (str(video_id), str(event.id))
                elif event.task_name == NSFW_IMAGE_MODERATION_TASK:
                    target_type = ImageModerationTargetType(payload["target_type"])
                    target_id = UUID(payload["target_id"])
                    staging_path = str(payload["staging_path"])
                    extension = str(payload["extension"])
                    job_args = (
                        target_type.value,
                        str(target_id),
                        staging_path,
                        extension,
                        str(event.id),
                    )
                else:
                    video_id = UUID(payload["video_id"])
                    video_job_id = UUID(payload["video_job_id"])
                    job_args = (str(video_id), str(video_job_id), str(event.id))
            except (KeyError, TypeError, ValueError):
                event.status = OutboxEventStatus.FAILED
                event.payload = None
                continue

            try:
                await redis.enqueue_job(
                    event.task_name,
                    *job_args,
                    _job_id=str(event.id),
                    _queue_name=queue_name,
                )
            except (RedisError, OSError, TimeoutError):
                await db.rollback()
                logger.warning(
                    "Could not enqueue outbox event %s to %s; it will be retried",
                    event.id,
                    queue_name,
                    exc_info=True,
                )
                return

            event.status = OutboxEventStatus.ENQUEUED
            event.payload = None

        await db.commit()


async def dispatch_outbox_events(ctx: dict[str, Any]) -> None:
    redis: ArqRedis = ctx["redis"]
    max_depth = settings.worker_heavy_queue_max_depth
    for queue_name, task_names in HEAVY_QUEUE_ROUTES:
        await _dispatch_queue_events(redis, queue_name, task_names, max_depth)


_redis_settings = RedisSettings.from_dsn(settings.redis_url)
_redis_settings = replace(
    _redis_settings,
    conn_timeout=5,
    conn_retries=5,
)


_on_startup, _on_shutdown, _on_job_start, _after_job_end = build_worker_hooks(
    worker_type=WorkerType.DISPATCHER,
    queue_name=OUTBOX_QUEUE_NAME,
    max_jobs=1,
)


class WorkerSettings:
    functions = [dispatch_outbox_events, recover_stale_video_jobs]
    cron_jobs = [
        cron(
            dispatch_outbox_events,
            second={0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55},
        ),
        cron(recover_stale_video_jobs, second=30),
    ]
    on_startup = _on_startup
    on_shutdown = _on_shutdown
    on_job_start = _on_job_start
    after_job_end = _after_job_end
    redis_settings = _redis_settings
    queue_name = OUTBOX_QUEUE_NAME
    max_jobs = 1
    job_timeout = 300
    max_tries = 1
    keep_result = 0
    health_check_interval = 15

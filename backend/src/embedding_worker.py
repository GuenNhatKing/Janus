import asyncio
import logging
from dataclasses import replace
from typing import Any
from uuid import UUID

from arq.connections import RedisSettings
from arq.worker import Retry

from app.core.config import settings
from app.core.constants import EMBEDDING_QUEUE_NAME, VIDEO_EMBEDDING_SYNC_TASK
from app.core.db_session import AsyncSessionLocal
from app.core.enums import OutboxEventStatus
from app.repositories.outbox_event import OutboxEventRepository
from app.services.video_embedding_services import (
    VideoEmbeddingService,
    preload_embedding_model,
)

logger = logging.getLogger(__name__)

MAX_EMBEDDING_JOB_TRIES = 3


async def startup(ctx: dict[str, Any]) -> None:
    await asyncio.to_thread(preload_embedding_model)


async def sync_video_embedding(
    ctx: dict[str, Any],
    video_id: str,
    outbox_event_id: str,
) -> None:
    video_uuid = UUID(video_id)
    event_uuid = UUID(outbox_event_id)
    job_try = int(ctx["job_try"])

    async with AsyncSessionLocal() as db:
        event = await OutboxEventRepository(db).get_by_id_for_update(event_uuid)
        if event is None or event.status in {
            OutboxEventStatus.COMPLETED,
            OutboxEventStatus.FAILED,
            OutboxEventStatus.EXPIRED,
        }:
            return
        if event.task_name != VIDEO_EMBEDDING_SYNC_TASK:
            event.status = OutboxEventStatus.FAILED
            event.payload = None
            await db.commit()
            return
        event.status = OutboxEventStatus.ENQUEUED
        event.payload = None
        await db.commit()

    try:
        async with AsyncSessionLocal() as db:
            await VideoEmbeddingService(db).sync_video(video_uuid)
    except Exception:
        if job_try >= MAX_EMBEDDING_JOB_TRIES:
            async with AsyncSessionLocal() as db:
                event = await OutboxEventRepository(db).get_by_id_for_update(
                    event_uuid
                )
                if event is not None:
                    event.status = OutboxEventStatus.FAILED
                    event.payload = None
                    await db.commit()
            logger.exception(
                "Video embedding synchronization failed for video %s",
                video_uuid,
            )
            raise

        logger.warning(
            "Video embedding attempt %s/%s failed for video %s",
            job_try,
            MAX_EMBEDDING_JOB_TRIES,
            video_uuid,
            exc_info=True,
        )
        raise Retry()

    async with AsyncSessionLocal() as db:
        event = await OutboxEventRepository(db).get_by_id_for_update(event_uuid)
        if event is not None:
            event.status = OutboxEventStatus.COMPLETED
            event.payload = None
            await db.commit()


_redis_settings = RedisSettings.from_dsn(settings.redis_url)
_redis_settings = replace(_redis_settings, conn_timeout=5, conn_retries=5)


class VideoEmbeddingWorkerSettings:
    functions = [sync_video_embedding]
    on_startup = startup
    redis_settings = _redis_settings
    queue_name = EMBEDDING_QUEUE_NAME
    max_jobs = 1
    job_timeout = 300
    max_tries = MAX_EMBEDDING_JOB_TRIES
    keep_result = 0
    health_check_interval = 15

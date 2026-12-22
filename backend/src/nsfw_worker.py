import asyncio
import logging
import shutil
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import UUID

from arq.connections import RedisSettings
from arq.worker import Retry

from app.ai.nsfw.constants import (
    CHECKPOINT_PATH,
    MODEL_VERSION,
    NSFW_JOB_TIMEOUT,
    NSFW_MAX_JOB_TRIES,
    NSFW_QUEUE_NAME,
)
from app.ai.nsfw.main import NSFWVideoModerator
from app.ai.nsfw.services import AIModerationService
from app.core.config import settings
from app.core.db_session import AsyncSessionLocal
from app.core.enums import JobStatus, OutboxEventStatus, VideoStatus
from app.repositories.outbox_event import OutboxEventRepository
from app.repositories.video import VideoRepository
from app.repositories.video_job import VideoJobRepository
from app.services.storage_services import StorageService

logger = logging.getLogger(__name__)
_moderator: NSFWVideoModerator | None = None


def _get_moderator() -> NSFWVideoModerator:
    global _moderator
    if _moderator is None:
        _moderator = NSFWVideoModerator(
            checkpoint_path=CHECKPOINT_PATH,
            model_version=MODEL_VERSION,
        )
    return _moderator


async def startup(ctx: dict[str, Any]) -> None:
    ctx["moderator"] = await asyncio.to_thread(_get_moderator)


async def process_nsfw_moderation(
    ctx: dict[str, Any],
    video_id: str,
    video_job_id: str,
    outbox_event_id: str,
) -> None:
    video_uuid = UUID(video_id)
    job_uuid = UUID(video_job_id)
    event_uuid = UUID(outbox_event_id)
    job_try = int(ctx["job_try"])
    work_dir = Path("/tmp/janus-nsfw") / str(video_uuid)
    source_path = work_dir / "source.mp4"

    try:
        async with AsyncSessionLocal() as db:
            video = await VideoRepository(db).get_by_id_for_update(video_uuid)
            job = await VideoJobRepository(db).get_by_id_for_update(job_uuid)
            event = await OutboxEventRepository(db).get_by_id_for_update(event_uuid)
            if (
                video is None
                or job is None
                or event is None
                or video.deleted_at is not None
                or video.status != VideoStatus.AI_MODERATING
                or job.status == JobStatus.SUCCEEDED
                or event.status in {
                    OutboxEventStatus.FAILED,
                    OutboxEventStatus.EXPIRED,
                    OutboxEventStatus.COMPLETED,
                }
            ):
                return
            storage_path = video.storage_path
            event.status = OutboxEventStatus.ENQUEUED
            event.payload = None
            await db.commit()

        await asyncio.to_thread(shutil.rmtree, work_dir, True)
        work_dir.mkdir(parents=True, exist_ok=True)
        await StorageService().download_file(storage_path, source_path)

        async with AsyncSessionLocal() as db:
            await AIModerationService(db, ctx["moderator"]).process(
                video_uuid,
                str(source_path),
                job_uuid,
            )
            event = await OutboxEventRepository(db).get_by_id_for_update(event_uuid)
            if event is not None:
                event.status = OutboxEventStatus.COMPLETED
                event.payload = None
            await db.commit()
    except Exception as exc:
        if job_try >= NSFW_MAX_JOB_TRIES:
            async with AsyncSessionLocal() as db:
                moderation = await __import__(
                    "app.repositories.ai_moderation",
                    fromlist=["AIModerationRepository"],
                ).AIModerationRepository(db).get_by_video_category_version(
                    video_uuid,
                    __import__(
                        "app.core.enums",
                        fromlist=["AIModerationCategory"],
                    ).AIModerationCategory.NSFW,
                    MODEL_VERSION,
                    for_update=True,
                )
                video = await VideoRepository(db).get_by_id_for_update(video_uuid)
                job = await VideoJobRepository(db).get_by_id_for_update(job_uuid)
                event = await OutboxEventRepository(db).get_by_id_for_update(event_uuid)
                if moderation is not None:
                    from app.core.enums import AIModerationStatus
                    moderation.status = AIModerationStatus.FAILED
                if video is not None and video.status == VideoStatus.AI_MODERATING:
                    video.status = VideoStatus.FAILED
                if job is not None:
                    job.status = JobStatus.FAILED
                    job.error_message = str(exc)[:4000]
                if event is not None:
                    event.status = OutboxEventStatus.FAILED
                    event.payload = None
                await db.commit()
            logger.exception("NSFW moderation failed for video %s", video_uuid)
            raise
        logger.warning(
            "NSFW moderation attempt %s/%s failed for video %s",
            job_try,
            NSFW_MAX_JOB_TRIES,
            video_uuid,
            exc_info=True,
        )
        raise Retry()
    finally:
        await asyncio.to_thread(shutil.rmtree, work_dir, True)


_redis_settings = RedisSettings.from_dsn(settings.redis_url)
_redis_settings = replace(_redis_settings, conn_timeout=5, conn_retries=5)


class NSFWWorkerSettings:
    functions = [process_nsfw_moderation]
    on_startup = startup
    redis_settings = _redis_settings
    queue_name = NSFW_QUEUE_NAME
    max_jobs = 1
    job_timeout = NSFW_JOB_TIMEOUT
    max_tries = NSFW_MAX_JOB_TRIES
    keep_result = 0
    health_check_interval = 15

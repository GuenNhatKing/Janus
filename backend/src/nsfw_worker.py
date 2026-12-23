import asyncio
import logging
import shutil
from dataclasses import replace
from typing import Any
from uuid import UUID

from arq.connections import RedisSettings
from arq.worker import Retry

from app.ai.nsfw.constants import (
    CHECKPOINT_PATH,
    MODEL_VERSION,
    NSFW_JOB_TIMEOUT,
    NSFW_MAX_JOB_TRIES,
    NSFW_MODERATION_TASK,
    NSFW_MODERATOR_CONTEXT_KEY,
    NSFW_QUEUE_NAME,
    NSFW_SOURCE_FILENAME,
    NSFW_TEMP_DIR,
)
from app.ai.nsfw.main import NSFWVideoModerator
from app.core.config import settings
from app.core.db_session import AsyncSessionLocal
from app.core.enums import (
    AIModerationCategory,
    JobName,
    OutboxEventStatus,
    VideoStatus,
)
from app.core.exceptions import VideoProcessingError
from app.core.messages import AIModerationMessage
from app.repositories.outbox_event import OutboxEventRepository
from app.repositories.video import VideoRepository
from app.repositories.video_job import VideoJobRepository
from app.services.ai_moderation_services import AIModerationService
from app.services.redis_services import RedisService
from app.services.storage_services import StorageService

logger = logging.getLogger(__name__)


async def startup(ctx: dict[str, Any]) -> None:
    ctx[NSFW_MODERATOR_CONTEXT_KEY] = await asyncio.to_thread(
        NSFWVideoModerator,
        checkpoint_path=CHECKPOINT_PATH,
        model_version=MODEL_VERSION,
    )


async def process_nsfw_moderation(
    ctx: dict[str, Any],
    video_id: str,
    video_job_id: str,
    outbox_event_id: str,
) -> None:
    video_uuid = UUID(video_id)
    video_job_uuid = UUID(video_job_id)
    outbox_event_uuid = UUID(outbox_event_id)
    job_try = int(ctx["job_try"])
    work_dir = NSFW_TEMP_DIR / str(video_uuid)
    video_path = work_dir / NSFW_SOURCE_FILENAME

    try:
        async with AsyncSessionLocal() as db:
            video = await VideoRepository(db).get_by_id(video_uuid)
            job = await VideoJobRepository(db).get_by_id(video_job_uuid)
            event = await OutboxEventRepository(db).get_by_id(outbox_event_uuid)

            if event is not None and event.status in {
                OutboxEventStatus.COMPLETED,
                OutboxEventStatus.FAILED,
                OutboxEventStatus.EXPIRED,
            }:
                return
            if (
                video is None
                or job is None
                or event is None
                or video.deleted_at is not None
                or job.video_id != video_uuid
                or job.job_name != JobName.NSFW_MODERATING
                or event.task_name != NSFW_MODERATION_TASK
            ):
                raise VideoProcessingError(AIModerationMessage.MODERATION_JOB_INVALID.value)

            if video.status == VideoStatus.FAILED:
                await AIModerationService(db, RedisService(ctx["redis"])).mark_moderation_failed(
                    video_uuid,
                    video_job_uuid,
                    outbox_event_uuid,
                    AIModerationCategory.NSFW,
                    MODEL_VERSION,
                    JobName.NSFW_MODERATING,
                    NSFW_MODERATION_TASK,
                    AIModerationMessage.VIDEO_ALREADY_FAILED.value,
                )
                return
            if video.status != VideoStatus.AI_MODERATING:
                raise ValueError(AIModerationMessage.MODERATION_JOB_INVALID.value)

            storage_path = video.storage_path

        await asyncio.to_thread(work_dir.mkdir, parents=True, exist_ok=True)
        await StorageService().download_file(storage_path, video_path)

        async with AsyncSessionLocal() as db:
            await AIModerationService(db, RedisService(ctx["redis"])).process_moderation(
                video_uuid,
                video_job_uuid,
                outbox_event_uuid,
                str(video_path),
                AIModerationCategory.NSFW,
                MODEL_VERSION,
                JobName.NSFW_MODERATING,
                NSFW_MODERATION_TASK,
                ctx[NSFW_MODERATOR_CONTEXT_KEY],
            )
    except Exception as exc:
        if job_try >= NSFW_MAX_JOB_TRIES:
            async with AsyncSessionLocal() as db:
                await AIModerationService(db, RedisService(ctx["redis"])).mark_moderation_failed(
                    video_uuid,
                    video_job_uuid,
                    outbox_event_uuid,
                    AIModerationCategory.NSFW,
                    MODEL_VERSION,
                    JobName.NSFW_MODERATING,
                    NSFW_MODERATION_TASK,
                    str(exc),
                )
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
        await asyncio.to_thread(
            shutil.rmtree,
            work_dir,
            ignore_errors=True,
        )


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

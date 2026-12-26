import asyncio
import logging
import shutil
from dataclasses import replace
from typing import Any
from uuid import UUID

from arq.connections import RedisSettings
from arq.worker import Retry

from app.ai.violence.constants import (
    CHECKPOINT_PATH,
    MODEL_VERSION,
    VIOLENCE_JOB_TIMEOUT,
    VIOLENCE_MAX_JOB_TRIES,
    VIOLENCE_MODERATION_TASK,
    VIOLENCE_MODERATOR_CONTEXT_KEY,
    VIOLENCE_QUEUE_NAME,
    VIOLENCE_SOURCE_FILENAME,
    VIOLENCE_TEMP_DIR,
)
from app.ai.violence.main import ViolenceVideoModerator
from app.core.config import settings
from app.core.db_session import AsyncSessionLocal
from app.core.enums import (
    AIModerationCategory,
    JobName,
    OutboxEventStatus,
    VideoStatus,
    WorkerType,
)
from app.core.exceptions import VideoProcessingError
from app.core.messages import AIModerationMessage
from app.repositories.outbox_event import OutboxEventRepository
from app.repositories.video import VideoRepository
from app.repositories.video_job import VideoJobRepository
from app.services.ai_moderation_services import AIModerationService
from app.services.storage_services import StorageService
from app.services.worker_heartbeat_services import build_worker_hooks

logger = logging.getLogger(__name__)


async def startup(ctx: dict[str, Any]) -> None:
    ctx[VIOLENCE_MODERATOR_CONTEXT_KEY] = await asyncio.to_thread(
        ViolenceVideoModerator,
        checkpoint_path=CHECKPOINT_PATH,
        model_version=MODEL_VERSION,
    )


async def process_violence_moderation(
    ctx: dict[str, Any],
    video_id: str,
    video_job_id: str,
    outbox_event_id: str,
) -> None:
    video_uuid = UUID(video_id)
    video_job_uuid = UUID(video_job_id)
    outbox_event_uuid = UUID(outbox_event_id)
    job_try = int(ctx["job_try"])
    work_dir = VIOLENCE_TEMP_DIR / str(video_uuid)
    video_path = work_dir / VIOLENCE_SOURCE_FILENAME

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
                or job.job_name != JobName.VIOLENCE_MODERATING
                or event.task_name != VIOLENCE_MODERATION_TASK
            ):
                raise VideoProcessingError(AIModerationMessage.MODERATION_JOB_INVALID.value)

            if video.status == VideoStatus.FAILED:
                await AIModerationService(db).mark_moderation_failed(
                    video_uuid,
                    video_job_uuid,
                    outbox_event_uuid,
                    AIModerationCategory.VIOLENCE,
                    MODEL_VERSION,
                    JobName.VIOLENCE_MODERATING,
                    VIOLENCE_MODERATION_TASK,
                    AIModerationMessage.VIDEO_ALREADY_FAILED.value,
                )
                return
            if video.status != VideoStatus.AI_MODERATING:
                raise ValueError(AIModerationMessage.MODERATION_JOB_INVALID.value)

            storage_path = video.storage_path

        await asyncio.to_thread(work_dir.mkdir, parents=True, exist_ok=True)
        await StorageService().download_file(storage_path, video_path)

        async with AsyncSessionLocal() as db:
            await AIModerationService(db).process_moderation(
                video_uuid,
                video_job_uuid,
                outbox_event_uuid,
                str(video_path),
                AIModerationCategory.VIOLENCE,
                MODEL_VERSION,
                JobName.VIOLENCE_MODERATING,
                VIOLENCE_MODERATION_TASK,
                ctx[VIOLENCE_MODERATOR_CONTEXT_KEY],
            )
    except Exception as exc:
        if job_try >= VIOLENCE_MAX_JOB_TRIES:
            async with AsyncSessionLocal() as db:
                await AIModerationService(db).mark_moderation_failed(
                    video_uuid,
                    video_job_uuid,
                    outbox_event_uuid,
                    AIModerationCategory.VIOLENCE,
                    MODEL_VERSION,
                    JobName.VIOLENCE_MODERATING,
                    VIOLENCE_MODERATION_TASK,
                    str(exc),
                )
            logger.exception(
                "Violence moderation failed for video %s",
                video_uuid,
            )
            raise

        logger.warning(
            "Violence moderation attempt %s/%s failed for video %s",
            job_try,
            VIOLENCE_MAX_JOB_TRIES,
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


_on_startup, _on_shutdown, _on_job_start, _after_job_end = build_worker_hooks(
    worker_type=WorkerType.VIOLENCE_MODERATOR,
    queue_name=VIOLENCE_QUEUE_NAME,
    max_jobs=1,
    custom_startup=startup,
)


class ViolenceWorkerSettings:
    functions = [process_violence_moderation]
    on_startup = _on_startup
    on_shutdown = _on_shutdown
    on_job_start = _on_job_start
    after_job_end = _after_job_end
    redis_settings = _redis_settings
    queue_name = VIOLENCE_QUEUE_NAME
    max_jobs = 1
    job_timeout = VIOLENCE_JOB_TIMEOUT
    max_tries = VIOLENCE_MAX_JOB_TRIES
    keep_result = 0
    health_check_interval = 15

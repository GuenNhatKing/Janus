import asyncio
import logging
import shutil
from dataclasses import replace
from typing import Any
from uuid import UUID

import torch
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
    WorkerType,
)
from app.services.ai_moderation_services import AIModerationService
from app.services.storage_services import StorageService
from app.services.worker_heartbeat_services import build_worker_hooks
from app.utils.gpu import (
    InsufficientGPUMemoryError,
    ensure_gpu_vram_or_defer,
)

logger = logging.getLogger(__name__)


async def startup(ctx: dict[str, Any]) -> None:
    moderator = await asyncio.to_thread(
        ViolenceVideoModerator,
        checkpoint_path=CHECKPOINT_PATH,
        model_version=MODEL_VERSION,
    )
    ctx[VIOLENCE_MODERATOR_CONTEXT_KEY] = moderator
    gpu_name = (
        torch.cuda.get_device_name(moderator.device)
        if moderator.device.type == "cuda"
        else None
    )
    logger.info(
        "Violence moderator initialized on device=%s gpu=%s use_amp=%s "
        "model_version=%s",
        moderator.device,
        gpu_name or "none",
        moderator.use_amp,
        moderator.model_version,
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
    moderator: ViolenceVideoModerator = ctx[VIOLENCE_MODERATOR_CONTEXT_KEY]

    try:
        await ensure_gpu_vram_or_defer(
            ctx,
            device=moderator.device,
            queue_name=VIOLENCE_QUEUE_NAME,
            min_free_mb=settings.gpu_min_free_vram_mb_violence,
            defer_seconds=settings.gpu_vram_defer_seconds,
        )
    except InsufficientGPUMemoryError:
        if job_try < VIOLENCE_MAX_JOB_TRIES:
            raise Retry(defer=settings.gpu_vram_defer_seconds)
        async with AsyncSessionLocal() as db:
            await AIModerationService(db).requeue_deferred_moderation_event(
                video_id=video_uuid,
                video_job_id=video_job_uuid,
                outbox_event_id=outbox_event_uuid,
                job_name=JobName.VIOLENCE_MODERATING,
                task_name=VIOLENCE_MODERATION_TASK,
            )
        return

    try:
        async with AsyncSessionLocal() as db:
            storage_path = await AIModerationService(
                db
            ).resolve_moderation_storage_path(
                video_id=video_uuid,
                video_job_id=video_job_uuid,
                outbox_event_id=outbox_event_uuid,
                category=AIModerationCategory.VIOLENCE,
                model_version=MODEL_VERSION,
                job_name=JobName.VIOLENCE_MODERATING,
                task_name=VIOLENCE_MODERATION_TASK,
            )
            if storage_path is None:
                return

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

import asyncio
import logging
import shutil
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import UUID

import torch
from arq.connections import RedisSettings
from arq.worker import Retry

from app.ai.audio.constants import (
    AUDIO_JOB_TIMEOUT,
    AUDIO_MAX_JOB_TRIES,
    AUDIO_MODERATION_TASK,
    AUDIO_MODERATOR_CONTEXT_KEY,
    AUDIO_QUEUE_NAME,
    AUDIO_SOURCE_FILENAME,
    AUDIO_TEMP_DIR,
    CHECKPOINT_PATH,
    MODEL_VERSION,
)
from app.ai.audio.main import AudioVideoModerator
from app.core.config import settings
from app.core.db_session import AsyncSessionLocal
from app.core.enums import AIModerationCategory, JobName, WorkerType
from app.services.ai_moderation_services import AIModerationService
from app.services.storage_services import StorageService
from app.services.worker_heartbeat_services import build_worker_hooks
from app.utils.gpu import (
    InsufficientGPUMemoryError,
    check_gpu_vram_available,
    ensure_cuda_device,
    ensure_gpu_vram_or_defer,
)

logger = logging.getLogger(__name__)


async def startup(ctx: dict[str, Any]) -> None:
    device = ensure_cuda_device()
    _, free_mb, total_mb = check_gpu_vram_available(
        device,
        settings.gpu_min_free_vram_mb_audio,
    )
    cache_dir = settings.audio_cache_dir.strip()
    download_root = cache_dir if cache_dir and Path(cache_dir).is_dir() else None
    moderator = await asyncio.to_thread(
        AudioVideoModerator,
        checkpoint_path=CHECKPOINT_PATH,
        model_version=MODEL_VERSION,
        asr_model_size=settings.audio_asr_model_size,
        asr_language=settings.audio_asr_language,
        download_root=download_root,
        device=str(device),
    )
    ctx[AUDIO_MODERATOR_CONTEXT_KEY] = moderator
    gpu_name = (
        torch.cuda.get_device_name(moderator.device)
        if moderator.device.type == "cuda"
        else None
    )
    logger.info(
        "Audio moderator initialized on device=%s gpu=%s free_vram=%sMiB "
        "total_vram=%sMiB asr_model=%s model_version=%s",
        moderator.device,
        gpu_name or "none",
        free_mb,
        total_mb,
        moderator.asr_model_size,
        moderator.model_version,
    )


async def process_audio_moderation(
    ctx: dict[str, Any],
    video_id: str,
    video_job_id: str,
    outbox_event_id: str,
) -> None:
    video_uuid = UUID(video_id)
    video_job_uuid = UUID(video_job_id)
    outbox_event_uuid = UUID(outbox_event_id)
    job_try = int(ctx["job_try"])
    work_dir = AUDIO_TEMP_DIR / str(video_uuid)
    video_path = work_dir / AUDIO_SOURCE_FILENAME
    moderator: AudioVideoModerator = ctx[AUDIO_MODERATOR_CONTEXT_KEY]

    try:
        await ensure_gpu_vram_or_defer(
            ctx,
            device=moderator.device,
            queue_name=AUDIO_QUEUE_NAME,
            min_free_mb=settings.gpu_min_free_vram_mb_audio,
            defer_seconds=settings.gpu_vram_defer_seconds,
        )
    except InsufficientGPUMemoryError:
        if job_try < AUDIO_MAX_JOB_TRIES:
            raise Retry(defer=settings.gpu_vram_defer_seconds)
        async with AsyncSessionLocal() as db:
            await AIModerationService(db).requeue_deferred_moderation_event(
                video_id=video_uuid,
                video_job_id=video_job_uuid,
                outbox_event_id=outbox_event_uuid,
                job_name=JobName.AUDIO_MODERATING,
                task_name=AUDIO_MODERATION_TASK,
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
                category=AIModerationCategory.AUDIO,
                model_version=MODEL_VERSION,
                job_name=JobName.AUDIO_MODERATING,
                task_name=AUDIO_MODERATION_TASK,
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
                AIModerationCategory.AUDIO,
                MODEL_VERSION,
                JobName.AUDIO_MODERATING,
                AUDIO_MODERATION_TASK,
                moderator,
            )
    except Exception as exc:
        if job_try >= AUDIO_MAX_JOB_TRIES:
            async with AsyncSessionLocal() as db:
                await AIModerationService(db).mark_moderation_failed(
                    video_uuid,
                    video_job_uuid,
                    outbox_event_uuid,
                    AIModerationCategory.AUDIO,
                    MODEL_VERSION,
                    JobName.AUDIO_MODERATING,
                    AUDIO_MODERATION_TASK,
                    str(exc),
                )
            logger.exception("Audio moderation failed for video %s", video_uuid)
            raise

        logger.warning(
            "Audio moderation attempt %s/%s failed for video %s",
            job_try,
            AUDIO_MAX_JOB_TRIES,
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
    worker_type=WorkerType.AUDIO_MODERATOR,
    queue_name=AUDIO_QUEUE_NAME,
    max_jobs=1,
    custom_startup=startup,
)


class AudioWorkerSettings:
    functions = [process_audio_moderation]
    on_startup = _on_startup
    on_shutdown = _on_shutdown
    on_job_start = _on_job_start
    after_job_end = _after_job_end
    redis_settings = _redis_settings
    queue_name = AUDIO_QUEUE_NAME
    max_jobs = 1
    job_timeout = AUDIO_JOB_TIMEOUT
    max_tries = AUDIO_MAX_JOB_TRIES
    keep_result = 0
    health_check_interval = 15

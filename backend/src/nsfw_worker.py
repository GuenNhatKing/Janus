import asyncio
import logging
import shutil
from dataclasses import replace
from typing import Any
from uuid import UUID

import torch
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
    ImageModerationTargetType,
    JobName,
    WorkerType,
)
from app.services.ai_moderation_services import AIModerationService
from app.services.image_moderation_services import ImageModerationService
from app.services.storage_services import StorageService
from app.services.worker_heartbeat_services import build_worker_hooks
from app.utils.gpu import (
    InsufficientGPUMemoryError,
    ensure_gpu_vram_or_defer,
)

logger = logging.getLogger(__name__)


async def startup(ctx: dict[str, Any]) -> None:
    moderator = await asyncio.to_thread(
        NSFWVideoModerator,
        checkpoint_path=CHECKPOINT_PATH,
        model_version=MODEL_VERSION,
        image_threshold=settings.nsfw_image_threshold,
    )
    ctx[NSFW_MODERATOR_CONTEXT_KEY] = moderator
    gpu_name = (
        torch.cuda.get_device_name(moderator.device)
        if moderator.device.type == "cuda"
        else None
    )
    logger.info(
        "NSFW moderator initialized on device=%s gpu=%s model_version=%s",
        moderator.device,
        gpu_name or "none",
        moderator.model_version,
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
    moderator: NSFWVideoModerator = ctx[NSFW_MODERATOR_CONTEXT_KEY]

    try:
        await ensure_gpu_vram_or_defer(
            ctx,
            device=moderator.device,
            queue_name=NSFW_QUEUE_NAME,
            min_free_mb=settings.gpu_min_free_vram_mb_nsfw,
            defer_seconds=settings.gpu_vram_defer_seconds,
        )
    except InsufficientGPUMemoryError:
        if job_try < NSFW_MAX_JOB_TRIES:
            raise Retry(defer=settings.gpu_vram_defer_seconds)
        async with AsyncSessionLocal() as db:
            await AIModerationService(db).requeue_deferred_moderation_event(
                video_id=video_uuid,
                video_job_id=video_job_uuid,
                outbox_event_id=outbox_event_uuid,
                job_name=JobName.NSFW_MODERATING,
                task_name=NSFW_MODERATION_TASK,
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
                category=AIModerationCategory.NSFW,
                model_version=MODEL_VERSION,
                job_name=JobName.NSFW_MODERATING,
                task_name=NSFW_MODERATION_TASK,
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
                AIModerationCategory.NSFW,
                MODEL_VERSION,
                JobName.NSFW_MODERATING,
                NSFW_MODERATION_TASK,
                ctx[NSFW_MODERATOR_CONTEXT_KEY],
            )
    except Exception as exc:
        if job_try >= NSFW_MAX_JOB_TRIES:
            async with AsyncSessionLocal() as db:
                await AIModerationService(db).mark_moderation_failed(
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


async def process_nsfw_image_moderation(
    ctx: dict[str, Any],
    target_type: str,
    target_id: str,
    staging_path: str,
    extension: str,
    outbox_event_id: str,
) -> None:
    parsed_target_type = ImageModerationTargetType(target_type)
    target_uuid = UUID(target_id)
    outbox_event_uuid = UUID(outbox_event_id)
    job_try = int(ctx["job_try"])
    work_dir = NSFW_TEMP_DIR / f"img-{outbox_event_uuid}"
    image_path = work_dir / f"candidate.{extension}"
    storage_service = StorageService()
    moderator: NSFWVideoModerator = ctx[NSFW_MODERATOR_CONTEXT_KEY]

    try:
        await ensure_gpu_vram_or_defer(
            ctx,
            device=moderator.device,
            queue_name=NSFW_QUEUE_NAME,
            min_free_mb=settings.gpu_min_free_vram_mb_nsfw,
            defer_seconds=settings.gpu_vram_defer_seconds,
        )
    except InsufficientGPUMemoryError:
        raise Retry(defer=settings.gpu_vram_defer_seconds)

    try:
        async with AsyncSessionLocal() as db:
            service = ImageModerationService(db, storage_service)
            is_current = await service.is_current_pending(
                target_type=parsed_target_type,
                target_id=target_uuid,
                staging_path=staging_path,
                outbox_event_id=outbox_event_uuid,
            )
            if not is_current:
                await service.complete_stale_event(
                    staging_path=staging_path,
                    outbox_event_id=outbox_event_uuid,
                )
                return

        await asyncio.to_thread(work_dir.mkdir, parents=True, exist_ok=True)
        await storage_service.download_file(staging_path, image_path)

        async with AsyncSessionLocal() as db:
            await ImageModerationService(db, storage_service).process_image_moderation(
                target_type=parsed_target_type,
                target_id=target_uuid,
                staging_path=staging_path,
                extension=extension,
                outbox_event_id=outbox_event_uuid,
                image_path=str(image_path),
                moderator=ctx[NSFW_MODERATOR_CONTEXT_KEY],
            )
    except Exception:
        if job_try >= NSFW_MAX_JOB_TRIES:
            async with AsyncSessionLocal() as db:
                await ImageModerationService(
                    db,
                    storage_service,
                ).mark_image_moderation_failed(
                    target_type=parsed_target_type,
                    target_id=target_uuid,
                    staging_path=staging_path,
                    outbox_event_id=outbox_event_uuid,
                )
            logger.exception(
                "NSFW image moderation failed for %s %s",
                parsed_target_type.value,
                target_uuid,
            )
            raise

        logger.warning(
            "NSFW image moderation attempt %s/%s failed for %s %s",
            job_try,
            NSFW_MAX_JOB_TRIES,
            parsed_target_type.value,
            target_uuid,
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
    worker_type=WorkerType.NSFW_MODERATOR,
    queue_name=NSFW_QUEUE_NAME,
    max_jobs=1,
    custom_startup=startup,
)


class NSFWWorkerSettings:
    functions = [process_nsfw_moderation, process_nsfw_image_moderation]
    on_startup = _on_startup
    on_shutdown = _on_shutdown
    on_job_start = _on_job_start
    after_job_end = _after_job_end
    redis_settings = _redis_settings
    queue_name = NSFW_QUEUE_NAME
    max_jobs = 1
    job_timeout = NSFW_JOB_TIMEOUT
    max_tries = NSFW_MAX_JOB_TRIES
    keep_result = 0
    health_check_interval = 15

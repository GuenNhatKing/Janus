import logging
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from arq.connections import RedisSettings
from arq.worker import Retry

from app.core.config import settings
from app.core.constants import MAX_VIDEO_JOB_TRIES, VIDEO_QUEUE_NAME
from app.core.db_session import AsyncSessionLocal
from app.core.enums import (
    JobName,
    JobStatus,
    NotificationType,
    OutboxEventStatus,
    VideoStatus,
    WorkerType,
)
from app.core.exceptions import VideoDurationExceededError, VideoProcessingError
from app.core.messages import VideoMessage
from app.repositories.ai_moderation import AIModerationRepository
from app.repositories.outbox_event import (
    OutboxEventRepository,
    abort_if_job_event_inactive,
)
from app.repositories.video import VideoRepository
from app.repositories.video_job import VideoJobRepository
from app.services.ai_moderation_services import AIModerationService
from app.services.notification_services import NotificationService
from app.services.storage_services import StorageService
from app.services.video_processing_services import VideoProcessingService
from app.services.worker_heartbeat_services import build_worker_hooks

logger = logging.getLogger(__name__)


async def _finish_failed(
    video_id: UUID,
    job_id: UUID,
    event_id: UUID,
    error: str,
) -> None:
    async with AsyncSessionLocal() as db:
        video = await VideoRepository(db).get_by_id_for_update(video_id)
        job = await VideoJobRepository(db).get_by_id_for_update(job_id)
        event = await OutboxEventRepository(db).get_by_id_for_update(event_id)
        should_abort, mutated = abort_if_job_event_inactive(job, event)
        if should_abort:
            if mutated:
                await db.commit()
            return
        if video is not None:
            previous_status = video.status
            video.status = VideoStatus.FAILED
            if (
                video.deleted_at is None
                and previous_status != VideoStatus.FAILED
            ):
                await NotificationService(db).create_video_status_notification(
                    recipient_id=video.owner_id,
                    video_id=video.id,
                    notification_type=NotificationType.VIDEO_FAILED,
                    video_caption=video.caption,
                    reason=error[:300] if error else None,
                    via_outbox=True,
                )
        if job is not None:
            job.status = JobStatus.FAILED
            job.error_message = error[:4000]
            job.completed_at = datetime.now(timezone.utc)
        if event is not None:
            event.status = OutboxEventStatus.FAILED
            event.payload = None
        await db.commit()


async def process_video(
    ctx: dict[str, Any],
    video_id: str,
    video_job_id: str,
    outbox_event_id: str,
) -> None:
    video_uuid = UUID(video_id)
    job_uuid = UUID(video_job_id)
    event_uuid = UUID(outbox_event_id)
    job_try = int(ctx["job_try"])

    async with AsyncSessionLocal() as db:
        video_repo = VideoRepository(db)
        job_repo = VideoJobRepository(db)
        event_repo = OutboxEventRepository(db)
        video = await video_repo.get_by_id_for_update(video_uuid)
        job = await job_repo.get_by_id_for_update(job_uuid)
        event = await event_repo.get_by_id_for_update(event_uuid)

        should_abort, mutated = abort_if_job_event_inactive(job, event)
        if should_abort:
            if mutated:
                await db.commit()
            return
        if job is not None and job.status == JobStatus.SUCCEEDED:
            event.status = OutboxEventStatus.COMPLETED
            event.payload = None
            await db.commit()
            return
        event.status = OutboxEventStatus.ENQUEUED
        event.payload = None
        if (
            video is None
            or job is None
            or job.video_id != video_uuid
            or job.job_name != JobName.TRANSCODING
            or video.deleted_at is not None
            or video.status != VideoStatus.TRANSCODING
        ):
            await db.rollback()
            await _finish_failed(
                video_uuid, job_uuid, event_uuid,
                VideoMessage.TRANSCODING_JOB_INVALID.value,
            )
            return
        job.status = JobStatus.RUNNING
        job.retry_count += 1
        job.started_at = datetime.now(timezone.utc)
        job.completed_at = None
        job.error_message = None
        await db.commit()

    try:
        metadata = await VideoProcessingService(StorageService()).process(video_uuid)
    except VideoDurationExceededError as exc:
        await _finish_failed(video_uuid, job_uuid, event_uuid, str(exc))
        return
    except Exception as exc:
        if job_try >= MAX_VIDEO_JOB_TRIES:
            await _finish_failed(video_uuid, job_uuid, event_uuid, str(exc))
            logger.exception("Video processing failed after retries: %s", video_uuid)
            raise
        logger.warning(
            "Video processing attempt %s/%s failed: %s",
            job_try,
            MAX_VIDEO_JOB_TRIES,
            video_uuid,
            exc_info=True,
        )
        raise Retry()

    async with AsyncSessionLocal() as db:
        video = await VideoRepository(db).get_by_id_for_update(video_uuid)
        if video is None:
            raise VideoProcessingError(
                VideoMessage.VIDEO_JOB_COMPLETION_DATA_NOT_FOUND.value
            )
        moderations = await AIModerationRepository(db).get_by_video_for_update(
            video_uuid
        )
        job = await VideoJobRepository(db).get_by_id_for_update(job_uuid)
        event = await OutboxEventRepository(db).get_by_id_for_update(event_uuid)
        if job is None or event is None:
            raise VideoProcessingError(
                VideoMessage.VIDEO_JOB_COMPLETION_DATA_NOT_FOUND.value
            )
        should_abort, mutated = abort_if_job_event_inactive(job, event)
        if should_abort:
            if mutated:
                await db.commit()
            return
        if video.deleted_at is not None:
            video.status = VideoStatus.FAILED
            job.status = JobStatus.FAILED
            job.error_message = VideoMessage.VIDEO_DELETED_DURING_TRANSCODING.value
            event.status = OutboxEventStatus.FAILED
        else:
            video.width = metadata.width
            video.height = metadata.height
            video.video_duration_ms = metadata.video_duration_ms
            video.thumbnail_path = f"hls/{video.id}/thumb.jpg"
            video.hls_master_path = f"hls/{video.id}/master.m3u8"
            video.status = VideoStatus.AI_MODERATING
            job.status = JobStatus.SUCCEEDED
            job.error_message = None
            event.status = OutboxEventStatus.COMPLETED
            await AIModerationService(db).schedule_ai_moderations(
                video,
                moderations,
            )
        job.completed_at = datetime.now(timezone.utc)
        event.payload = None
        await db.commit()


_redis_settings = RedisSettings.from_dsn(settings.redis_url)
_redis_settings = replace(_redis_settings, conn_timeout=5, conn_retries=5)


_on_startup, _on_shutdown, _on_job_start, _after_job_end = build_worker_hooks(
    worker_type=WorkerType.VIDEO_TRANSCODER,
    queue_name=VIDEO_QUEUE_NAME,
    max_jobs=1,
)


class VideoWorkerSettings:
    functions = [process_video]
    on_startup = _on_startup
    on_shutdown = _on_shutdown
    on_job_start = _on_job_start
    after_job_end = _after_job_end
    redis_settings = _redis_settings
    queue_name = VIDEO_QUEUE_NAME
    max_jobs = 1
    job_timeout = 3600
    max_tries = MAX_VIDEO_JOB_TRIES
    keep_result = 3600
    health_check_interval = 15

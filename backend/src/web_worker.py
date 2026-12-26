import logging
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from arq import cron
from arq.connections import ArqRedis, RedisSettings
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.constants import (
    EMAIL_MODERATION_ACTION_TASK,
    EMAIL_QUEUE_NAME,
    EMAIL_VERIFICATION_OTP_TASK,
    NOTIFICATION_CACHE_SYNC_TASK,
    VIDEO_FEED_SYNC_TASK,
    WEB_WORKER_QUEUE_NAME,
)
from app.core.db_session import AsyncSessionLocal
from app.core.enums import (
    OutboxEventStatus,
    UserModerationActionType,
    WorkerType,
)
from app.core.job_payloads import (
    UserModerationActionEmailJobPayload,
    VerificationOTPJobPayload,
)
from app.repositories.outbox_event import OutboxEventRepository
from app.repositories.video import VideoRepository
from app.repositories.video_label import VideoLabelRepository
from app.services.notification_services import NotificationService
from app.services.redis_services import RedisService
from app.services.stale_job_recovery_services import recover_stale_video_jobs
from app.services.video_tracking_services import (
    LATEST_VIDEO_INDEX_MAX_ITEMS,
    VideoFeedIndexService,
    VideoTrackingFlushService,
    decay_trending_labels,
)
from app.services.worker_heartbeat_services import build_worker_hooks

logger = logging.getLogger(__name__)

EMAIL_TASK_NAMES = (
    EMAIL_VERIFICATION_OTP_TASK,
    EMAIL_MODERATION_ACTION_TASK,
)
FEED_SYNC_BATCH_SIZE = 100


async def _dispatch_email_events(redis: ArqRedis) -> None:
    if not await redis.exists(f"{EMAIL_QUEUE_NAME}:health-check"):
        return

    available = settings.worker_email_queue_max_depth - await redis.zcard(
        EMAIL_QUEUE_NAME
    )
    if available <= 0:
        return

    async with AsyncSessionLocal() as db:
        outbox_repo = OutboxEventRepository(db)
        events = await outbox_repo.get_pending_for_update(
            limit=available,
            task_names=EMAIL_TASK_NAMES,
        )
        if not events:
            return

        for event in events:
            payload = event.payload
            if payload is None:
                event.status = OutboxEventStatus.FAILED
                continue

            if event.task_name == EMAIL_MODERATION_ACTION_TASK:
                try:
                    user_id = UUID(payload["user_id"])
                    recipient = str(payload["recipient"])
                    display_name = str(payload["display_name"])
                    action_type = UserModerationActionType(payload["action_type"])
                    reason = str(payload["reason"])
                    expires_at_value = payload.get("expires_at")
                    expires_at = (
                        datetime.fromisoformat(expires_at_value)
                        if expires_at_value is not None
                        else None
                    )
                except (KeyError, TypeError, ValueError):
                    event.status = OutboxEventStatus.FAILED
                    event.payload = None
                    continue

                if expires_at is not None and expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=timezone.utc)
                job_payload = UserModerationActionEmailJobPayload(
                    event_id=event.id,
                    user_id=user_id,
                    recipient=recipient,
                    display_name=display_name,
                    action_type=action_type,
                    reason=reason,
                    expires_at=expires_at,
                )
                try:
                    await redis.enqueue_job(
                        event.task_name,
                        job_payload,
                        _job_id=str(event.id),
                        _queue_name=EMAIL_QUEUE_NAME,
                    )
                except (RedisError, OSError, TimeoutError):
                    await db.rollback()
                    logger.warning(
                        "Could not enqueue email outbox event %s; it will be retried",
                        event.id,
                        exc_info=True,
                    )
                    return

            elif event.task_name == EMAIL_VERIFICATION_OTP_TASK:
                try:
                    user_id = UUID(payload["user_id"])
                    recipient = str(payload["recipient"])
                    otp = str(payload["otp"])
                    expires_at = datetime.fromisoformat(payload["expires_at"])
                except (KeyError, TypeError, ValueError):
                    event.status = OutboxEventStatus.FAILED
                    event.payload = None
                    continue

                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=timezone.utc)
                remaining = expires_at - datetime.now(timezone.utc)
                if remaining.total_seconds() <= 0:
                    event.status = OutboxEventStatus.EXPIRED
                    event.payload = None
                    continue

                job_payload = VerificationOTPJobPayload(
                    event_id=event.id,
                    user_id=user_id,
                    recipient=recipient,
                    otp=otp,
                    expires_at=expires_at,
                )
                try:
                    await redis.enqueue_job(
                        event.task_name,
                        job_payload,
                        _job_id=str(event.id),
                        _queue_name=EMAIL_QUEUE_NAME,
                        _expires=remaining,
                    )
                except (RedisError, OSError, TimeoutError):
                    await db.rollback()
                    logger.warning(
                        "Could not enqueue email outbox event %s; it will be retried",
                        event.id,
                        exc_info=True,
                    )
                    return
            else:
                event.status = OutboxEventStatus.FAILED
                event.payload = None
                continue

            event.status = OutboxEventStatus.ENQUEUED
            event.payload = None

        await db.commit()


async def _sync_feed_index_events(redis: ArqRedis) -> None:
    feed_index_service = VideoFeedIndexService(RedisService(redis))

    async with AsyncSessionLocal() as db:
        outbox_repo = OutboxEventRepository(db)
        video_repo = VideoRepository(db)
        video_label_repo = VideoLabelRepository(db)
        events = await outbox_repo.get_pending_for_update(
            limit=FEED_SYNC_BATCH_SIZE,
            task_names=(VIDEO_FEED_SYNC_TASK,),
        )
        if not events:
            return

        for event in events:
            payload = event.payload
            if payload is None:
                event.status = OutboxEventStatus.FAILED
                continue

            try:
                video_id = UUID(payload["video_id"])
            except (KeyError, TypeError, ValueError):
                event.status = OutboxEventStatus.FAILED
                event.payload = None
                continue

            video = await video_repo.get_by_id(video_id)
            try:
                if video is None or video.deleted_at is not None:
                    await feed_index_service.remove_video(
                        video_id,
                        raise_on_error=True,
                    )
                else:
                    labels = await video_label_repo.get_labels_by_video_id(video.id)
                    await feed_index_service.sync_video(
                        video,
                        labels,
                        raise_on_error=True,
                    )
            except (RedisError, OSError, TimeoutError):
                await db.commit()
                logger.warning(
                    "Could not synchronize feed index event %s; it will be retried",
                    event.id,
                    exc_info=True,
                )
                return

            event.status = OutboxEventStatus.COMPLETED
            event.payload = None

        await db.commit()


async def _sync_notification_cache_events(redis: ArqRedis) -> None:
    redis_service = RedisService(redis)

    async with AsyncSessionLocal() as db:
        outbox_repo = OutboxEventRepository(db)
        notification_service = NotificationService(db, redis_service=redis_service)
        events = await outbox_repo.get_pending_for_update(
            limit=FEED_SYNC_BATCH_SIZE,
            task_names=(NOTIFICATION_CACHE_SYNC_TASK,),
        )
        if not events:
            return

        for event in events:
            payload = event.payload
            if payload is None:
                event.status = OutboxEventStatus.FAILED
                continue

            try:
                user_id = UUID(payload["user_id"])
            except (KeyError, TypeError, ValueError):
                event.status = OutboxEventStatus.FAILED
                event.payload = None
                continue

            try:
                await notification_service.sync_user_cache(
                    user_id,
                    raise_on_error=True,
                )
            except (RedisError, OSError, TimeoutError):
                await db.commit()
                logger.warning(
                    "Could not synchronize notification cache event %s; "
                    "it will be retried",
                    event.id,
                    exc_info=True,
                )
                return

            event.status = OutboxEventStatus.COMPLETED
            event.payload = None

        await db.commit()


async def dispatch_web_outbox_events(ctx: dict[str, Any]) -> None:
    redis: ArqRedis = ctx["redis"]
    await _dispatch_email_events(redis)
    await _sync_feed_index_events(redis)
    await _sync_notification_cache_events(redis)


async def flush_video_tracking_events(ctx: dict[str, Any]) -> None:
    async with AsyncSessionLocal() as db:
        service = VideoTrackingFlushService(
            db,
            RedisService(ctx["redis"]),
        )
        while await service.flush():
            continue


async def decay_video_trending_labels(ctx: dict[str, Any]) -> None:
    await decay_trending_labels(RedisService(ctx["redis"]))


async def warmup_feed_index_if_empty(redis: ArqRedis) -> int:
    if await redis.zcard("videos:latest") > 0:
        return 0

    feed_index_service = VideoFeedIndexService(RedisService(redis))
    async with AsyncSessionLocal() as db:
        rows = await VideoRepository(db).get_latest_published_for_feed_index(
            LATEST_VIDEO_INDEX_MAX_ITEMS
        )

    for video, labels in rows:
        await feed_index_service.sync_video(video, labels)
    return len(rows)


async def startup(ctx: dict[str, Any]) -> None:
    redis: ArqRedis = ctx["redis"]
    try:
        warmed = await warmup_feed_index_if_empty(redis)
        if warmed:
            logger.info("Warmed up web feed index with %s published videos", warmed)
    except (RedisError, OSError, TimeoutError):
        logger.warning(
            "Could not warm up web feed index on startup",
            exc_info=True,
        )
    await dispatch_web_outbox_events(ctx)


_redis_settings = RedisSettings.from_dsn(settings.redis_url)
_redis_settings = replace(
    _redis_settings,
    conn_timeout=5,
    conn_retries=5,
)


_on_startup, _on_shutdown, _on_job_start, _after_job_end = build_worker_hooks(
    worker_type=WorkerType.WEB_WORKER,
    queue_name=WEB_WORKER_QUEUE_NAME,
    max_jobs=1,
    custom_startup=startup,
)


class WebWorkerSettings:
    functions = [
        dispatch_web_outbox_events,
        flush_video_tracking_events,
        decay_video_trending_labels,
        recover_stale_video_jobs,
    ]
    cron_jobs = [
        cron(
            dispatch_web_outbox_events,
            second={0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55},
        ),
        cron(flush_video_tracking_events, second=0),
        cron(decay_video_trending_labels, hour=0, minute=0, second=0),
        cron(recover_stale_video_jobs, second=30),
    ]
    on_startup = _on_startup
    on_shutdown = _on_shutdown
    on_job_start = _on_job_start
    after_job_end = _after_job_end
    redis_settings = _redis_settings
    queue_name = WEB_WORKER_QUEUE_NAME
    max_jobs = 1
    job_timeout = 300
    max_tries = 1
    keep_result = 0
    health_check_interval = 15

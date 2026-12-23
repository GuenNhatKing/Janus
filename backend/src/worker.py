import asyncio
import logging
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from arq import cron
from arq.connections import ArqRedis, RedisSettings
from redis.exceptions import RedisError

from app.ai.nsfw.constants import NSFW_MODERATION_TASK, NSFW_QUEUE_NAME
from app.ai.violence.constants import (
    VIOLENCE_MODERATION_TASK,
    VIOLENCE_QUEUE_NAME,
)
from app.core.config import settings
from app.core.constants import (
    EMAIL_MODERATION_ACTION_TASK,
    EMAIL_QUEUE_NAME,
    EMAIL_VERIFICATION_OTP_TASK,
    OUTBOX_QUEUE_NAME,
    VIDEO_PROCESSING_TASK,
    VIDEO_QUEUE_NAME,
)
from app.core.db_session import AsyncSessionLocal
from app.core.enums import OutboxEventStatus, UserModerationActionType
from app.core.job_payloads import (
    UserModerationActionEmailJobPayload,
    VerificationOTPJobPayload,
)
from app.repositories.outbox_event import OutboxEventRepository
from app.services.redis_services import RedisService
from app.services.video_tracking_services import (
    VideoTrackingFlushService,
    decay_trending_labels,
)

logger = logging.getLogger(__name__)

OUTBOX_BATCH_SIZE = 100


async def dispatch_outbox_events(ctx: dict[str, Any]) -> None:
    redis: ArqRedis = ctx["redis"]

    async with AsyncSessionLocal() as db:
        outbox_repo = OutboxEventRepository(db)
        events = await outbox_repo.get_pending_for_update(OUTBOX_BATCH_SIZE)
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
                except (RedisError, OSError, asyncio.TimeoutError):
                    await db.rollback()
                    logger.warning(
                        "Could not enqueue outbox event %s; it will be retried",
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
                except (RedisError, OSError, asyncio.TimeoutError):
                    await db.rollback()
                    logger.warning(
                        "Could not enqueue outbox event %s; it will be retried",
                        event.id,
                        exc_info=True,
                    )
                    return

            elif event.task_name == VIDEO_PROCESSING_TASK:
                try:
                    video_id = UUID(payload["video_id"])
                    video_job_id = UUID(payload["video_job_id"])
                except (KeyError, TypeError, ValueError):
                    event.status = OutboxEventStatus.FAILED
                    event.payload = None
                    continue

                try:
                    await redis.enqueue_job(
                        event.task_name,
                        str(video_id),
                        str(video_job_id),
                        str(event.id),
                        _job_id=str(event.id),
                        _queue_name=VIDEO_QUEUE_NAME,
                    )
                except (RedisError, OSError, asyncio.TimeoutError):
                    await db.rollback()
                    logger.warning(
                        "Could not enqueue outbox event %s; it will be retried",
                        event.id,
                        exc_info=True,
                    )
                    return
            elif event.task_name == NSFW_MODERATION_TASK:
                try:
                    video_id = UUID(payload["video_id"])
                    video_job_id = UUID(payload["video_job_id"])
                except (KeyError, TypeError, ValueError):
                    event.status = OutboxEventStatus.FAILED
                    event.payload = None
                    continue

                try:
                    await redis.enqueue_job(
                        event.task_name,
                        str(video_id),
                        str(video_job_id),
                        str(event.id),
                        _job_id=str(event.id),
                        _queue_name=NSFW_QUEUE_NAME,
                    )
                except (RedisError, OSError, asyncio.TimeoutError):
                    await db.rollback()
                    logger.warning(
                        "Could not enqueue outbox event %s; it will be retried",
                        event.id,
                        exc_info=True,
                    )
                    return
            elif event.task_name == VIOLENCE_MODERATION_TASK:
                try:
                    video_id = UUID(payload["video_id"])
                    video_job_id = UUID(payload["video_job_id"])
                except (KeyError, TypeError, ValueError):
                    event.status = OutboxEventStatus.FAILED
                    event.payload = None
                    continue

                try:
                    await redis.enqueue_job(
                        event.task_name,
                        str(video_id),
                        str(video_job_id),
                        str(event.id),
                        _job_id=str(event.id),
                        _queue_name=VIOLENCE_QUEUE_NAME,
                    )
                except (RedisError, OSError, asyncio.TimeoutError):
                    await db.rollback()
                    logger.warning(
                        "Could not enqueue outbox event %s; it will be retried",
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


_redis_settings = RedisSettings.from_dsn(settings.redis_url)
_redis_settings = replace(
    _redis_settings,
    conn_timeout=5,
    conn_retries=5,
)


class WorkerSettings:
    functions = [
        dispatch_outbox_events,
        flush_video_tracking_events,
        decay_video_trending_labels,
    ]
    cron_jobs = [
        cron(
            dispatch_outbox_events,
            second={0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55},
        ),
        cron(flush_video_tracking_events, second=0),
        cron(decay_video_trending_labels, hour=0, minute=0, second=0),
    ]
    redis_settings = _redis_settings
    queue_name = OUTBOX_QUEUE_NAME
    max_jobs = 1
    job_timeout = 300
    max_tries = 1
    keep_result = 0
    health_check_interval = 15

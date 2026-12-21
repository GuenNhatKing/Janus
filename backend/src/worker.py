import asyncio
import hmac
import logging
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from arq import cron, func
from arq.connections import ArqRedis, RedisSettings
from arq.worker import Retry
from redis.exceptions import RedisError

from app.core.config import settings
from app.core.constants import EMAIL_VERIFICATION_OTP_TASK
from app.core.db_session import AsyncSessionLocal
from app.core.enums import OutboxEventStatus
from app.core.security import hash_email_otp
from app.models.outbox_event import OutboxEvent
from app.repositories.email_verification_otp import EmailVerificationOTPRepository
from app.repositories.outbox_event import OutboxEventRepository
from app.services.email_services import EmailService

logger = logging.getLogger(__name__)

MAX_JOB_TRIES = 3
OUTBOX_BATCH_SIZE = 100


@dataclass(slots=True)
class VerificationOTPJobPayload:
    event_id: UUID
    user_id: UUID
    recipient: str
    otp: str
    expires_at: datetime

    def __repr__(self) -> str:
        return (
            f"VerificationOTPJobPayload(event_id={self.event_id!r}, "
            f"user_id={self.user_id!r}, recipient={self.recipient!r}, "
            "otp='[REDACTED]')"
        )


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

            if event.task_name == EMAIL_VERIFICATION_OTP_TASK:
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

            elif event.task_name == "process_video":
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
                        _queue_name="janus:video:queue",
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


async def send_verification_otp(
    ctx: dict[str, Any],
    payload: VerificationOTPJobPayload,
) -> None:
    job_try = int(ctx["job_try"])

    async with AsyncSessionLocal() as db:
        outbox_repo = OutboxEventRepository(db)
        event = await outbox_repo.get_by_id_for_update(payload.event_id)
        if event is None or event.status in {
            OutboxEventStatus.COMPLETED,
            OutboxEventStatus.FAILED,
            OutboxEventStatus.EXPIRED,
        }:
            return

        otp_repo = EmailVerificationOTPRepository(db)
        otp_record = await otp_repo.get_by_user_id_for_update(payload.user_id)
        now = datetime.now(timezone.utc)

        expires_at = otp_record.expires_at if otp_record is not None else None
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)

        if (
            otp_record is None
            or expires_at is None
            or expires_at <= now
            or payload.expires_at <= now
            or not hmac.compare_digest(
                otp_record.code_hash,
                hash_email_otp(payload.otp),
            )
        ):
            event.status = OutboxEventStatus.EXPIRED
            event.payload = None
            await db.commit()
            return

        event.status = OutboxEventStatus.ENQUEUED
        event.payload = None

        try:
            await EmailService().send_verification_otp(
                payload.recipient,
                payload.otp,
            )
        except Exception:
            if job_try >= MAX_JOB_TRIES:
                event.status = OutboxEventStatus.FAILED
                await db.commit()
                raise

            await db.rollback()
            raise Retry()

        event.status = OutboxEventStatus.COMPLETED
        await db.commit()


_redis_settings = RedisSettings.from_dsn(settings.redis_url)
_redis_settings = replace(
    _redis_settings,
    conn_timeout=5,
    conn_retries=5,
)


class WorkerSettings:
    functions = [
        func(send_verification_otp, keep_result=0),
    ]
    cron_jobs = [
        cron(
            dispatch_outbox_events,
            second={0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55},
        ),
    ]
    redis_settings = _redis_settings
    max_jobs = 10
    job_timeout = 300
    max_tries = MAX_JOB_TRIES
    keep_result = 3600
    health_check_interval = 15

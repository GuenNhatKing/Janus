import hmac
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any

from arq import func
from arq.connections import RedisSettings
from arq.worker import Retry

from app.core.config import settings
from app.core.constants import EMAIL_QUEUE_NAME
from app.core.db_session import AsyncSessionLocal
from app.core.enums import OutboxEventStatus, WorkerType
from app.core.job_payloads import (
    UserModerationActionEmailJobPayload,
    VerificationOTPJobPayload,
)
from app.core.security import hash_email_otp
from app.repositories.email_verification_otp import EmailVerificationOTPRepository
from app.repositories.outbox_event import OutboxEventRepository
from app.services.email_services import EmailService
from app.services.worker_heartbeat_services import build_worker_hooks

MAX_EMAIL_JOB_TRIES = 3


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
            if job_try >= MAX_EMAIL_JOB_TRIES:
                event.status = OutboxEventStatus.FAILED
                await db.commit()
                raise

            await db.rollback()
            raise Retry()

        event.status = OutboxEventStatus.COMPLETED
        await db.commit()


async def send_user_moderation_action_email(
    ctx: dict[str, Any],
    payload: UserModerationActionEmailJobPayload,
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
        event.status = OutboxEventStatus.ENQUEUED
        event.payload = None
        try:
            await EmailService().send_user_moderation_action(
                recipient=payload.recipient,
                display_name=payload.display_name,
                action_type=payload.action_type,
                reason=payload.reason,
                expires_at=payload.expires_at,
            )
        except Exception:
            if job_try >= MAX_EMAIL_JOB_TRIES:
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


_on_startup, _on_shutdown, _on_job_start, _after_job_end = build_worker_hooks(
    worker_type=WorkerType.EMAIL_WORKER,
    queue_name=EMAIL_QUEUE_NAME,
    max_jobs=10,
)


class EmailWorkerSettings:
    functions = [
        func(send_verification_otp, keep_result=0),
        func(send_user_moderation_action_email, keep_result=0),
    ]
    on_startup = _on_startup
    on_shutdown = _on_shutdown
    on_job_start = _on_job_start
    after_job_end = _after_job_end
    redis_settings = _redis_settings
    queue_name = EMAIL_QUEUE_NAME
    max_jobs = 10
    job_timeout = 300
    max_tries = MAX_EMAIL_JOB_TRIES
    keep_result = 3600
    health_check_interval = 15

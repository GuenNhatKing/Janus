from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import video_worker
from app.ai.nsfw.constants import MODEL_VERSION as NSFW_MODEL_VERSION
from app.ai.nsfw.constants import NSFW_MODERATION_TASK
from app.core.constants import MAX_VIDEO_JOB_TRIES, VIDEO_PROCESSING_TASK
from app.core.enums import (
    AIModerationCategory,
    AIModerationStatus,
    JobName,
    JobStatus,
    NotificationType,
    OutboxEventStatus,
    VideoStatus,
    WorkerStatus,
    WorkerType,
)
from app.models.ai_moderation import AIModeration
from app.models.ai_moderation_evidence import AIModerationEvidence
from app.models.notification import Notification
from app.models.outbox_event import OutboxEvent
from app.models.user import User
from app.models.video import Video
from app.models.video_job import VideoJob
from app.models.worker_node import WorkerNode
from app.services.ai_moderation_services import AIModerationService
from app.services.stale_job_recovery_services import StaleJobRecoveryService


def _patch_session_local(
    monkeypatch: pytest.MonkeyPatch,
    module: Any,
    db_session: AsyncSession,
) -> None:
    @asynccontextmanager
    async def _session_cm() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    monkeypatch.setattr(module, "AsyncSessionLocal", _session_cm)


async def _create_video(
    db_session: AsyncSession,
    status: VideoStatus,
    suffix: str,
) -> Video:
    user = User(
        email=f"stale-{suffix}@example.com",
        username=f"stale_{suffix}",
        display_name=f"Stale {suffix}",
        password_hash="hashed",
        is_email_verified=True,
    )
    db_session.add(user)
    await db_session.flush()

    video = Video(
        owner_id=user.id,
        storage_path=f"raw/{user.id}/source.mp4",
        mime_type="video/mp4",
        size_bytes=1024,
        status=status,
    )
    db_session.add(video)
    await db_session.commit()
    await db_session.refresh(video)
    return video


@pytest.mark.asyncio
async def test_online_worker_holding_job_is_not_recovered_before_hard_timeout(
    db_session: AsyncSession,
) -> None:
    now = datetime.now(timezone.utc)
    video = await _create_video(db_session, VideoStatus.TRANSCODING, "alive")
    event = OutboxEvent(
        task_name=VIDEO_PROCESSING_TASK,
        payload=None,
        status=OutboxEventStatus.ENQUEUED,
    )
    db_session.add(event)
    await db_session.flush()

    job = VideoJob(
        video_id=video.id,
        job_name=JobName.TRANSCODING,
        status=JobStatus.RUNNING,
        retry_count=1,
        active_outbox_event_id=event.id,
        started_at=now - timedelta(minutes=10),
    )
    worker_node = WorkerNode(
        instance_id="VIDEO_TRANSCODER:gpu-1:1",
        worker_type=WorkerType.VIDEO_TRANSCODER,
        hostname="gpu-1",
        pid=1,
        queue_name="janus:video:queue",
        status=WorkerStatus.BUSY,
        active_jobs_count=1,
        max_jobs=1,
        current_job_id=str(event.id),
        started_at=now - timedelta(minutes=20),
        last_heartbeat_at=now - timedelta(seconds=10),
    )
    db_session.add_all([job, worker_node])
    await db_session.commit()

    requeued, failed = await StaleJobRecoveryService(db_session).recover_stale_jobs()
    assert (requeued, failed) == (0, 0)

    await db_session.refresh(job)
    await db_session.refresh(event)
    assert job.status == JobStatus.RUNNING
    assert event.status == OutboxEventStatus.ENQUEUED


@pytest.mark.asyncio
async def test_orphan_running_transcoding_job_recovers_and_expires_old_event(
    db_session: AsyncSession,
) -> None:
    now = datetime.now(timezone.utc)
    video = await _create_video(db_session, VideoStatus.TRANSCODING, "orphan_tc")
    old_event = OutboxEvent(
        task_name=VIDEO_PROCESSING_TASK,
        payload=None,
        status=OutboxEventStatus.ENQUEUED,
    )
    db_session.add(old_event)
    await db_session.flush()

    job = VideoJob(
        video_id=video.id,
        job_name=JobName.TRANSCODING,
        status=JobStatus.RUNNING,
        retry_count=1,
        active_outbox_event_id=old_event.id,
        started_at=now - timedelta(minutes=5),
    )
    offline_worker = WorkerNode(
        instance_id="VIDEO_TRANSCODER:gpu-a:1",
        worker_type=WorkerType.VIDEO_TRANSCODER,
        hostname="gpu-a",
        pid=1,
        queue_name="janus:video:queue",
        status=WorkerStatus.OFFLINE,
        active_jobs_count=0,
        max_jobs=1,
        current_job_id=None,
        started_at=now - timedelta(minutes=30),
        last_heartbeat_at=now - timedelta(minutes=4),
    )
    db_session.add_all([job, offline_worker])
    await db_session.commit()

    requeued, failed = await StaleJobRecoveryService(db_session).recover_stale_jobs()
    assert (requeued, failed) == (1, 0)

    await db_session.refresh(job)
    await db_session.refresh(old_event)
    await db_session.refresh(video)

    assert old_event.status == OutboxEventStatus.EXPIRED
    assert old_event.payload is None
    assert job.status == JobStatus.PENDING
    assert job.started_at is None
    assert job.completed_at is None
    assert job.active_outbox_event_id is not None
    assert job.active_outbox_event_id != old_event.id
    assert video.status == VideoStatus.TRANSCODING

    new_event = await db_session.get(OutboxEvent, job.active_outbox_event_id)
    assert new_event is not None
    assert new_event.status == OutboxEventStatus.PENDING
    assert new_event.task_name == VIDEO_PROCESSING_TASK
    assert new_event.payload == {
        "video_id": str(video.id),
        "video_job_id": str(job.id),
    }


@pytest.mark.asyncio
async def test_hard_timeout_recovers_even_if_worker_is_online(
    db_session: AsyncSession,
) -> None:
    now = datetime.now(timezone.utc)
    video = await _create_video(db_session, VideoStatus.AI_MODERATING, "hard_ai")
    old_event = OutboxEvent(
        task_name=NSFW_MODERATION_TASK,
        payload=None,
        status=OutboxEventStatus.ENQUEUED,
    )
    db_session.add(old_event)
    await db_session.flush()

    moderation = AIModeration(
        video_id=video.id,
        category=AIModerationCategory.NSFW,
        status=AIModerationStatus.RUNNING,
        model_version=NSFW_MODEL_VERSION,
        review_threshold=Decimal("0.6000"),
        block_threshold=Decimal("0.9800"),
        max_score=None,
    )
    job = VideoJob(
        video_id=video.id,
        job_name=JobName.NSFW_MODERATING,
        status=JobStatus.RUNNING,
        retry_count=1,
        active_outbox_event_id=old_event.id,
        started_at=now - timedelta(minutes=70),
    )
    worker_node = WorkerNode(
        instance_id="NSFW_MODERATOR:gpu-1:2",
        worker_type=WorkerType.NSFW_MODERATOR,
        hostname="gpu-1",
        pid=2,
        queue_name="janus:nsfw:queue",
        status=WorkerStatus.BUSY,
        active_jobs_count=1,
        max_jobs=1,
        current_job_id=str(old_event.id),
        started_at=now - timedelta(hours=2),
        last_heartbeat_at=now - timedelta(seconds=5),
    )
    db_session.add_all([moderation, job, worker_node])
    await db_session.flush()
    db_session.add(
        AIModerationEvidence(
            ai_moderation_id=moderation.id,
            start_time_ms=0,
            end_time_ms=1000,
            max_score=Decimal("0.5500"),
        )
    )
    await db_session.commit()

    requeued, failed = await StaleJobRecoveryService(db_session).recover_stale_jobs()
    assert (requeued, failed) == (1, 0)

    await db_session.refresh(old_event)
    await db_session.refresh(job)
    await db_session.refresh(moderation)
    assert old_event.status == OutboxEventStatus.EXPIRED
    assert job.status == JobStatus.PENDING
    assert job.active_outbox_event_id != old_event.id
    assert moderation.status == AIModerationStatus.PENDING
    assert moderation.max_score is None
    evidences = list(
        (
            await db_session.execute(
                select(AIModerationEvidence).where(
                    AIModerationEvidence.ai_moderation_id == moderation.id
                )
            )
        )
        .scalars()
        .all()
    )
    assert evidences == []


@pytest.mark.asyncio
async def test_max_retries_stale_job_transitions_to_failed_and_notifies(
    db_session: AsyncSession,
) -> None:
    now = datetime.now(timezone.utc)
    video = await _create_video(db_session, VideoStatus.TRANSCODING, "max_retry")
    old_event = OutboxEvent(
        task_name=VIDEO_PROCESSING_TASK,
        payload=None,
        status=OutboxEventStatus.ENQUEUED,
    )
    db_session.add(old_event)
    await db_session.flush()

    job = VideoJob(
        video_id=video.id,
        job_name=JobName.TRANSCODING,
        status=JobStatus.RUNNING,
        retry_count=MAX_VIDEO_JOB_TRIES,
        active_outbox_event_id=old_event.id,
        started_at=now - timedelta(minutes=10),
    )
    db_session.add(job)
    await db_session.commit()

    requeued, failed = await StaleJobRecoveryService(db_session).recover_stale_jobs()
    assert (requeued, failed) == (0, 1)

    await db_session.refresh(job)
    await db_session.refresh(video)
    await db_session.refresh(old_event)
    assert old_event.status == OutboxEventStatus.EXPIRED
    assert job.status == JobStatus.FAILED
    assert video.status == VideoStatus.FAILED

    notifications = list(
        (
            await db_session.execute(
                select(Notification).where(
                    Notification.recipient_id == video.owner_id,
                    Notification.type == NotificationType.VIDEO_FAILED,
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(notifications) == 1


@pytest.mark.asyncio
async def test_old_redis_job_cannot_overwrite_published_or_reclaimed_video(
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
) -> None:
    _patch_session_local(monkeypatch, video_worker, db_session)

    video = await _create_video(db_session, VideoStatus.PUBLISHED, "fenced")
    old_event = OutboxEvent(
        task_name=VIDEO_PROCESSING_TASK,
        payload=None,
        status=OutboxEventStatus.ENQUEUED,
    )
    new_event = OutboxEvent(
        task_name=VIDEO_PROCESSING_TASK,
        payload=None,
        status=OutboxEventStatus.COMPLETED,
    )
    db_session.add_all([old_event, new_event])
    await db_session.flush()

    job = VideoJob(
        video_id=video.id,
        job_name=JobName.TRANSCODING,
        status=JobStatus.SUCCEEDED,
        retry_count=2,
        active_outbox_event_id=new_event.id,
    )
    db_session.add(job)
    await db_session.commit()

    # Worker cũ bật lại, lấy job E1 cũ còn sót trong Redis
    await video_worker.process_video(
        {"job_try": 1},
        str(video.id),
        str(job.id),
        str(old_event.id),
    )

    await db_session.refresh(video)
    await db_session.refresh(job)
    await db_session.refresh(old_event)
    assert video.status == VideoStatus.PUBLISHED
    assert job.status == JobStatus.SUCCEEDED
    assert old_event.status == OutboxEventStatus.EXPIRED


@pytest.mark.asyncio
async def test_ai_worker_preflight_skips_superseded_event(
    db_session: AsyncSession,
) -> None:
    video = await _create_video(db_session, VideoStatus.AI_MODERATING, "ai_preflight")
    old_event = OutboxEvent(
        task_name=NSFW_MODERATION_TASK,
        payload=None,
        status=OutboxEventStatus.ENQUEUED,
    )
    new_event = OutboxEvent(
        task_name=NSFW_MODERATION_TASK,
        payload=None,
        status=OutboxEventStatus.ENQUEUED,
    )
    db_session.add_all([old_event, new_event])
    await db_session.flush()

    job = VideoJob(
        video_id=video.id,
        job_name=JobName.NSFW_MODERATING,
        status=JobStatus.RUNNING,
        retry_count=2,
        active_outbox_event_id=new_event.id,
    )
    db_session.add(job)
    await db_session.commit()

    storage_path = await AIModerationService(
        db_session
    ).resolve_moderation_storage_path(
        video_id=video.id,
        video_job_id=job.id,
        outbox_event_id=old_event.id,
        category=AIModerationCategory.NSFW,
        model_version=NSFW_MODEL_VERSION,
        job_name=JobName.NSFW_MODERATING,
        task_name=NSFW_MODERATION_TASK,
    )
    assert storage_path is None
    await db_session.refresh(old_event)
    assert old_event.status == OutboxEventStatus.EXPIRED


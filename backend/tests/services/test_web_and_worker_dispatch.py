from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

import pytest
from conftest import FakeRedisClient
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

import embedding_worker
import web_worker
import worker
from app.ai.nsfw.constants import NSFW_MODERATION_TASK, NSFW_QUEUE_NAME
from app.ai.violence.constants import (
    VIOLENCE_MODERATION_TASK,
    VIOLENCE_QUEUE_NAME,
)
from app.core.constants import (
    EMAIL_QUEUE_NAME,
    EMAIL_VERIFICATION_OTP_TASK,
    EMBEDDING_QUEUE_NAME,
    VIDEO_EMBEDDING_SYNC_TASK,
    VIDEO_FEED_SYNC_TASK,
    VIDEO_PROCESSING_TASK,
    VIDEO_QUEUE_NAME,
)
from app.core.enums import OutboxEventStatus, VideoStatus, VideoVisibility
from app.models.outbox_event import OutboxEvent
from app.models.user import User
from app.models.video import Video


def _patch_session_local(
    monkeypatch: pytest.MonkeyPatch,
    module: Any,
    db_session: AsyncSession,
) -> None:
    @asynccontextmanager
    async def _session_cm() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    monkeypatch.setattr(module, "AsyncSessionLocal", _session_cm)


async def _create_published_video(db_session: AsyncSession, suffix: str) -> Video:
    user = User(
        email=f"worker{suffix}@example.com",
        username=f"workeruser{suffix}",
        display_name=f"Worker User {suffix}",
        password_hash="hashed",
        is_email_verified=True,
    )
    db_session.add(user)
    await db_session.flush()

    video = Video(
        owner_id=user.id,
        storage_path=f"raw/{user.id}/source.mp4",
        hls_master_path=f"hls/{user.id}/master.m3u8",
        mime_type="video/mp4",
        size_bytes=1024,
        status=VideoStatus.PUBLISHED,
        visibility=VideoVisibility.PUBLIC,
        published_at=datetime.now(timezone.utc),
    )
    db_session.add(video)
    await db_session.commit()
    await db_session.refresh(video)
    return video


@pytest.mark.asyncio
async def test_heavy_dispatcher_respects_health_check_and_slot_limit(
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
    fake_redis: FakeRedisClient,
) -> None:
    _patch_session_local(monkeypatch, worker, db_session)
    monkeypatch.setattr(worker.settings, "worker_heavy_queue_max_depth", 1)

    nsfw_event_1 = OutboxEvent(
        task_name=NSFW_MODERATION_TASK,
        payload={"video_id": str(uuid4()), "video_job_id": str(uuid4())},
        status=OutboxEventStatus.PENDING,
    )
    nsfw_event_2 = OutboxEvent(
        task_name=NSFW_MODERATION_TASK,
        payload={"video_id": str(uuid4()), "video_job_id": str(uuid4())},
        status=OutboxEventStatus.PENDING,
    )
    video_event = OutboxEvent(
        task_name=VIDEO_PROCESSING_TASK,
        payload={"video_id": str(uuid4()), "video_job_id": str(uuid4())},
        status=OutboxEventStatus.PENDING,
    )
    violence_event = OutboxEvent(
        task_name=VIOLENCE_MODERATION_TASK,
        payload={"video_id": str(uuid4()), "video_job_id": str(uuid4())},
        status=OutboxEventStatus.PENDING,
    )
    email_event = OutboxEvent(
        task_name=EMAIL_VERIFICATION_OTP_TASK,
        payload={
            "user_id": str(uuid4()),
            "recipient": "otp@example.com",
            "otp": "123456",
            "expires_at": (
                datetime.now(timezone.utc) + timedelta(minutes=10)
            ).isoformat(),
        },
        status=OutboxEventStatus.PENDING,
    )
    feed_event = OutboxEvent(
        task_name=VIDEO_FEED_SYNC_TASK,
        payload={"video_id": str(uuid4())},
        status=OutboxEventStatus.PENDING,
    )
    db_session.add_all(
        [
            nsfw_event_1,
            nsfw_event_2,
            video_event,
            violence_event,
            email_event,
            feed_event,
        ]
    )
    await db_session.commit()

    # Máy worker này chỉ bật nsfw-worker (chưa có health-check của video/violence)
    await fake_redis.set(f"{NSFW_QUEUE_NAME}:health-check", "ok")
    await worker.dispatch_outbox_events({"redis": fake_redis})

    assert len(fake_redis.enqueued_jobs) == 1
    assert fake_redis.enqueued_jobs[0]["queue_name"] == NSFW_QUEUE_NAME

    await db_session.refresh(nsfw_event_1)
    await db_session.refresh(nsfw_event_2)
    await db_session.refresh(video_event)
    await db_session.refresh(violence_event)
    await db_session.refresh(email_event)
    await db_session.refresh(feed_event)

    assert nsfw_event_1.status == OutboxEventStatus.ENQUEUED
    assert nsfw_event_1.payload is None
    assert nsfw_event_2.status == OutboxEventStatus.PENDING
    assert video_event.status == OutboxEventStatus.PENDING
    assert violence_event.status == OutboxEventStatus.PENDING
    assert email_event.status == OutboxEventStatus.PENDING
    assert feed_event.status == OutboxEventStatus.PENDING

    # Queue nsfw đã đầy slot (1/1) -> lần quét tiếp theo không rút thêm job
    await worker.dispatch_outbox_events({"redis": fake_redis})
    assert len(fake_redis.enqueued_jobs) == 1

    # Khi bật thêm violence-worker nhưng video-worker vẫn tắt -> chỉ lấy violence
    await fake_redis.set(f"{VIOLENCE_QUEUE_NAME}:health-check", "ok")
    await worker.dispatch_outbox_events({"redis": fake_redis})
    assert len(fake_redis.enqueued_jobs) == 2
    assert fake_redis.enqueued_jobs[1]["queue_name"] == VIOLENCE_QUEUE_NAME
    assert not await fake_redis.exists(f"{VIDEO_QUEUE_NAME}:health-check")


@pytest.mark.asyncio
async def test_web_worker_dispatches_email_syncs_feed_and_retries_on_redis_error(
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
    fake_redis: FakeRedisClient,
) -> None:
    _patch_session_local(monkeypatch, web_worker, db_session)
    video = await _create_published_video(db_session, "web1")

    email_event = OutboxEvent(
        task_name=EMAIL_VERIFICATION_OTP_TASK,
        payload={
            "user_id": str(uuid4()),
            "recipient": "otp@example.com",
            "otp": "654321",
            "expires_at": (
                datetime.now(timezone.utc) + timedelta(minutes=10)
            ).isoformat(),
        },
        status=OutboxEventStatus.PENDING,
    )
    feed_event = OutboxEvent(
        task_name=VIDEO_FEED_SYNC_TASK,
        payload={"video_id": str(video.id)},
        status=OutboxEventStatus.PENDING,
    )
    db_session.add_all([email_event, feed_event])
    await db_session.commit()

    # Khi email-worker chưa báo health-check -> không enqueue email, vẫn sync feed
    await web_worker.dispatch_web_outbox_events({"redis": fake_redis})
    await db_session.refresh(email_event)
    await db_session.refresh(feed_event)
    assert email_event.status == OutboxEventStatus.PENDING
    assert feed_event.status == OutboxEventStatus.COMPLETED
    assert feed_event.payload is None
    assert str(video.id) in await fake_redis.zrange("videos:latest", 0, -1)

    # Khi email-worker đã online -> enqueue email vào EMAIL_QUEUE_NAME
    await fake_redis.set(f"{EMAIL_QUEUE_NAME}:health-check", "ok")
    await web_worker.dispatch_web_outbox_events({"redis": fake_redis})
    await db_session.refresh(email_event)
    assert email_event.status == OutboxEventStatus.ENQUEUED
    assert len(fake_redis.enqueued_jobs) == 1
    assert fake_redis.enqueued_jobs[0]["queue_name"] == EMAIL_QUEUE_NAME

    # Khi Redis lỗi lúc sync feed -> giữ nguyên PENDING để retry
    retry_feed_event = OutboxEvent(
        task_name=VIDEO_FEED_SYNC_TASK,
        payload={"video_id": str(video.id)},
        status=OutboxEventStatus.PENDING,
    )
    db_session.add(retry_feed_event)
    await db_session.commit()

    async def _fail_sync(*args: Any, **kwargs: Any) -> None:
        raise RedisError("web redis temporarily down")

    monkeypatch.setattr(web_worker.VideoFeedIndexService, "sync_video", _fail_sync)
    await web_worker._sync_feed_index_events(fake_redis)
    await db_session.refresh(retry_feed_event)
    assert retry_feed_event.status == OutboxEventStatus.PENDING


@pytest.mark.asyncio
async def test_web_worker_warmup_feed_index_if_empty(
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
    fake_redis: FakeRedisClient,
) -> None:
    _patch_session_local(monkeypatch, web_worker, db_session)
    video = await _create_published_video(db_session, "warmup")

    warmed = await web_worker.warmup_feed_index_if_empty(fake_redis)
    assert warmed == 1
    assert str(video.id) in await fake_redis.zrange("videos:latest", 0, -1)

    # Đã có dữ liệu trong videos:latest -> bỏ qua warm-up
    warmed_again = await web_worker.warmup_feed_index_if_empty(fake_redis)
    assert warmed_again == 0


@pytest.mark.asyncio
async def test_heavy_dispatcher_routes_embedding_outbox_with_two_args(
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
    fake_redis: FakeRedisClient,
) -> None:
    _patch_session_local(monkeypatch, worker, db_session)
    monkeypatch.setattr(worker.settings, "worker_heavy_queue_max_depth", 1)

    video_id = uuid4()
    emb_event = OutboxEvent(
        task_name=VIDEO_EMBEDDING_SYNC_TASK,
        payload={"video_id": str(video_id)},
        status=OutboxEventStatus.PENDING,
    )
    db_session.add(emb_event)
    await db_session.commit()

    # Chưa có health-check của embedding-worker -> không lấy
    await worker.dispatch_outbox_events({"redis": fake_redis})
    assert fake_redis.enqueued_jobs == []

    await fake_redis.set(f"{EMBEDDING_QUEUE_NAME}:health-check", "ok")
    await worker.dispatch_outbox_events({"redis": fake_redis})
    assert len(fake_redis.enqueued_jobs) == 1
    job = fake_redis.enqueued_jobs[0]
    assert job["queue_name"] == EMBEDDING_QUEUE_NAME
    assert job["function_name"] == VIDEO_EMBEDDING_SYNC_TASK
    assert job["args"] == (str(video_id), str(emb_event.id))

    await db_session.refresh(emb_event)
    assert emb_event.status == OutboxEventStatus.ENQUEUED
    assert emb_event.payload is None


@pytest.mark.asyncio
async def test_embedding_worker_completes_outbox_event(
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
) -> None:
    _patch_session_local(monkeypatch, embedding_worker, db_session)
    video = await _create_published_video(db_session, "emb_worker")
    emb_event = OutboxEvent(
        task_name=VIDEO_EMBEDDING_SYNC_TASK,
        payload={"video_id": str(video.id)},
        status=OutboxEventStatus.ENQUEUED,
    )
    db_session.add(emb_event)
    await db_session.commit()

    called_ids: list[str] = []

    async def _fake_sync_video(
        self: embedding_worker.VideoEmbeddingService,
        video_id: UUID,
    ) -> bool:
        called_ids.append(str(video_id))
        return True

    monkeypatch.setattr(
        embedding_worker.VideoEmbeddingService,
        "sync_video",
        _fake_sync_video,
    )
    await embedding_worker.sync_video_embedding(
        {"job_try": 1},
        str(video.id),
        str(emb_event.id),
    )

    assert called_ids == [str(video.id)]
    await db_session.refresh(emb_event)
    assert emb_event.status == OutboxEventStatus.COMPLETED

    # Giao lặp message đã COMPLETED -> bỏ qua không chạy lại
    await embedding_worker.sync_video_embedding(
        {"job_try": 1},
        str(video.id),
        str(emb_event.id),
    )
    assert called_ids == [str(video.id)]

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from conftest import FakeRedisClient, FakeStorageService
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import web_worker
import worker
from app.ai.nsfw.constants import (
    BLOCK_THRESHOLD as NSFW_VIDEO_BLOCK_THRESHOLD,
)
from app.ai.nsfw.constants import (
    IMAGE_BLOCK_THRESHOLD,
    NSFW_IMAGE_MODERATION_TASK,
    NSFW_QUEUE_NAME,
)
from app.ai.nsfw.constants import MODEL_VERSION as NSFW_MODEL_VERSION
from app.ai.nsfw.constants import (
    REVIEW_THRESHOLD as NSFW_VIDEO_REVIEW_THRESHOLD,
)
from app.ai.nsfw.schemas import NSFWImageModerationResult
from app.ai.nsfw.utils.image import select_nearest_aspect_ratio_key
from app.ai.violence.constants import (
    BLOCK_THRESHOLD as VIOLENCE_BLOCK_THRESHOLD,
)
from app.ai.violence.constants import (
    REVIEW_THRESHOLD as VIOLENCE_REVIEW_THRESHOLD,
)
from app.core.constants import NOTIFICATION_CACHE_SYNC_TASK
from app.core.enums import (
    AIModerationStatus,
    ImageModerationTargetType,
    NotificationType,
    OutboxEventStatus,
    VideoStatus,
)
from app.core.exceptions import InvalidImageError
from app.models.notification import Notification
from app.models.outbox_event import OutboxEvent
from app.models.user import User
from app.models.video import Video
from app.services.image_moderation_services import ImageModerationService


class FakeImageModerator:
    def __init__(
        self,
        result: NSFWImageModerationResult | None = None,
        error: Exception | None = None,
    ) -> None:
        self.result = result
        self.error = error
        self.calls: int = 0

    def moderate_image(self, image_path: str) -> NSFWImageModerationResult:
        self.calls += 1
        if self.error is not None:
            raise self.error
        assert self.result is not None
        return self.result


def _patch_session_local(
    monkeypatch: pytest.MonkeyPatch,
    module: Any,
    db_session: AsyncSession,
) -> None:
    @asynccontextmanager
    async def _session_cm() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    monkeypatch.setattr(module, "AsyncSessionLocal", _session_cm)


def test_ai_threshold_defaults() -> None:
    assert NSFW_VIDEO_REVIEW_THRESHOLD == 0.60
    assert NSFW_VIDEO_BLOCK_THRESHOLD == 0.98
    assert IMAGE_BLOCK_THRESHOLD == 0.80
    assert VIOLENCE_REVIEW_THRESHOLD == 0.20
    assert VIOLENCE_BLOCK_THRESHOLD == 0.85


def test_select_nearest_aspect_ratio_key_supports_free_ratios() -> None:
    assert select_nearest_aspect_ratio_key(1920, 1080) == "16:9"
    assert select_nearest_aspect_ratio_key(1080, 1920) == "9:16"
    assert select_nearest_aspect_ratio_key(800, 800) == "1:1"
    assert select_nearest_aspect_ratio_key(400, 300) == "16:9"
    assert select_nearest_aspect_ratio_key(300, 400) == "1:1"
    assert select_nearest_aspect_ratio_key(300, 500) == "9:16"
    with pytest.raises(InvalidImageError):
        select_nearest_aspect_ratio_key(0, 100)


@pytest.mark.asyncio
async def test_image_moderation_approves_and_rejects_thumbnail(
    db_session: AsyncSession,
    fake_storage: FakeStorageService,
) -> None:
    user = User(
        email="thumbowner@example.com",
        username="thumbowner",
        display_name="Thumb Owner",
        password_hash="hashed",
        is_email_verified=True,
    )
    db_session.add(user)
    await db_session.flush()

    old_thumb = f"hls/{user.id}/thumb.jpg"
    video = Video(
        owner_id=user.id,
        storage_path=f"raw/{user.id}/source.mp4",
        mime_type="video/mp4",
        size_bytes=1024,
        status=VideoStatus.PUBLISHED,
        published_at=datetime.now(timezone.utc),
        thumbnail_path=old_thumb,
        caption="Video Demo",
    )
    db_session.add(video)
    await db_session.flush()

    staging_png = f"hls/{video.id}/thumb_pending_1.png"
    video.pending_thumbnail_path = staging_png
    fake_storage.files.add(staging_png)
    event_approve = OutboxEvent(
        task_name=NSFW_IMAGE_MODERATION_TASK,
        payload={
            "target_type": ImageModerationTargetType.VIDEO_THUMBNAIL.value,
            "target_id": str(video.id),
            "staging_path": staging_png,
            "extension": "png",
        },
        status=OutboxEventStatus.ENQUEUED,
    )
    db_session.add(event_approve)
    await db_session.commit()

    service = ImageModerationService(db_session, fake_storage)
    await service.process_image_moderation(
        target_type=ImageModerationTargetType.VIDEO_THUMBNAIL,
        target_id=video.id,
        staging_path=staging_png,
        extension="png",
        outbox_event_id=event_approve.id,
        image_path="dummy.png",
        moderator=FakeImageModerator(
            NSFWImageModerationResult(
                status=AIModerationStatus.ALLOW,
                score=Decimal("0.7500"),
                threshold=Decimal("0.8000"),
                model_version=NSFW_MODEL_VERSION,
            )
        ),
    )

    await db_session.refresh(video)
    assert video.thumbnail_path == f"hls/{video.id}/thumb.png"
    assert video.pending_thumbnail_path is None
    assert staging_png not in fake_storage.files
    assert f"hls/{video.id}/thumb.png" in fake_storage.files

    # Reject next thumbnail -> keep thumb.png, delete staging_rej
    staging_rej = f"hls/{video.id}/thumb_pending_2.jpg"
    video.pending_thumbnail_path = staging_rej
    fake_storage.files.add(staging_rej)
    event_reject = OutboxEvent(
        task_name=NSFW_IMAGE_MODERATION_TASK,
        payload={
            "target_type": ImageModerationTargetType.VIDEO_THUMBNAIL.value,
            "target_id": str(video.id),
            "staging_path": staging_rej,
            "extension": "jpg",
        },
        status=OutboxEventStatus.ENQUEUED,
    )
    db_session.add(event_reject)
    await db_session.commit()

    await service.process_image_moderation(
        target_type=ImageModerationTargetType.VIDEO_THUMBNAIL,
        target_id=video.id,
        staging_path=staging_rej,
        extension="jpg",
        outbox_event_id=event_reject.id,
        image_path="dummy.jpg",
        moderator=FakeImageModerator(
            NSFWImageModerationResult(
                status=AIModerationStatus.BLOCK,
                score=Decimal("0.8500"),
                threshold=Decimal("0.8000"),
                model_version=NSFW_MODEL_VERSION,
            )
        ),
    )

    await db_session.refresh(video)
    assert video.thumbnail_path == f"hls/{video.id}/thumb.png"
    assert video.pending_thumbnail_path is None
    assert staging_rej not in fake_storage.files

    notifications = (
        (
            await db_session.execute(
                select(Notification)
                .where(Notification.recipient_id == user.id)
                .order_by(Notification.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    assert [n.type for n in notifications] == [
        NotificationType.THUMBNAIL_APPROVED,
        NotificationType.THUMBNAIL_REJECTED,
    ]


@pytest.mark.asyncio
async def test_image_moderation_avatar_invalid_image_keeps_old_avatar(
    db_session: AsyncSession,
    fake_storage: FakeStorageService,
) -> None:
    old_avatar = f"avatars/{uuid4()}/current.jpg"
    user = User(
        email="avatarowner@example.com",
        username="avatarowner",
        display_name="Avatar Owner",
        password_hash="hashed",
        is_email_verified=True,
        avatar_url=old_avatar,
    )
    db_session.add(user)
    await db_session.flush()

    staging_path = f"avatars/{user.id}/pending_bad.webp"
    user.pending_avatar_path = staging_path
    fake_storage.files.add(staging_path)
    event = OutboxEvent(
        task_name=NSFW_IMAGE_MODERATION_TASK,
        payload={
            "target_type": ImageModerationTargetType.USER_AVATAR.value,
            "target_id": str(user.id),
            "staging_path": staging_path,
            "extension": "webp",
        },
        status=OutboxEventStatus.ENQUEUED,
    )
    db_session.add(event)
    await db_session.commit()

    service = ImageModerationService(db_session, fake_storage)
    await service.process_image_moderation(
        target_type=ImageModerationTargetType.USER_AVATAR,
        target_id=user.id,
        staging_path=staging_path,
        extension="webp",
        outbox_event_id=event.id,
        image_path="bad.webp",
        moderator=FakeImageModerator(
            error=InvalidImageError("Tệp hình ảnh không hợp lệ hoặc bị hỏng")
        ),
    )

    await db_session.refresh(user)
    assert user.avatar_url == old_avatar
    assert user.pending_avatar_path is None
    assert staging_path not in fake_storage.files

    notif = (
        await db_session.execute(
            select(Notification).where(Notification.recipient_id == user.id)
        )
    ).scalar_one()
    assert notif.type == NotificationType.AVATAR_REJECTED


@pytest.mark.asyncio
async def test_dispatcher_routes_nsfw_image_task_and_web_worker_syncs_notif_cache(
    monkeypatch: pytest.MonkeyPatch,
    db_session: AsyncSession,
    fake_redis: FakeRedisClient,
) -> None:
    _patch_session_local(monkeypatch, worker, db_session)
    _patch_session_local(monkeypatch, web_worker, db_session)
    monkeypatch.setattr(worker.settings, "worker_heavy_queue_max_depth", 2)

    target_id = uuid4()
    staging_path = f"avatars/{target_id}/pending_abc.jpg"
    img_event = OutboxEvent(
        task_name=NSFW_IMAGE_MODERATION_TASK,
        payload={
            "target_type": ImageModerationTargetType.USER_AVATAR.value,
            "target_id": str(target_id),
            "staging_path": staging_path,
            "extension": "jpg",
        },
        status=OutboxEventStatus.PENDING,
    )
    sync_event = OutboxEvent(
        task_name=NOTIFICATION_CACHE_SYNC_TASK,
        payload={"user_id": str(target_id)},
        status=OutboxEventStatus.PENDING,
    )
    db_session.add_all([img_event, sync_event])
    await db_session.commit()

    await fake_redis.set(f"{NSFW_QUEUE_NAME}:health-check", "ok")
    await worker.dispatch_outbox_events({"redis": fake_redis})
    assert len(fake_redis.enqueued_jobs) == 1
    job = fake_redis.enqueued_jobs[0]
    assert job["queue_name"] == NSFW_QUEUE_NAME
    assert job["function_name"] == NSFW_IMAGE_MODERATION_TASK
    assert job["args"] == (
        ImageModerationTargetType.USER_AVATAR.value,
        str(target_id),
        staging_path,
        "jpg",
        str(img_event.id),
    )

    await web_worker.dispatch_web_outbox_events({"redis": fake_redis})
    await db_session.refresh(sync_event)
    assert sync_event.status == OutboxEventStatus.COMPLETED
    cached = await fake_redis.hgetall(f"notif:state:{target_id}")
    assert cached == {"unread": "0", "version": "1"}

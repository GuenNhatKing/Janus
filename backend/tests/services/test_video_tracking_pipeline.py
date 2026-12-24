import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from conftest import FakeRedisClient
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    VideoStatus,
    VideoTrackingActionType,
    VideoVisibility,
)
from app.models.label import Label
from app.models.user import User
from app.models.video import Video
from app.models.video_tracking_log import VideoTrackingLog
from app.services.redis_services import RedisService
from app.services.video_feed_services import VideoFeedService
from app.services.video_tracking_services import (
    LATEST_VIDEO_INDEX_MAX_ITEMS,
    USER_SEEN_MAX_ITEMS,
    VIDEO_LABEL_INDEX_MAX_ITEMS,
    VideoFeedIndexService,
    VideoTrackingFlushService,
    VideoTrackingService,
    decay_trending_labels,
)


async def _create_user(db_session: AsyncSession, suffix: str = "1") -> User:
    user = User(
        email=f"track{suffix}@example.com",
        username=f"trackuser{suffix}",
        display_name=f"Track User {suffix}",
        password_hash="hashed",
        is_email_verified=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


async def _create_video(
    db_session: AsyncSession,
    owner: User,
    *,
    status: VideoStatus = VideoStatus.PUBLISHED,
    visibility: VideoVisibility = VideoVisibility.PUBLIC,
    hls_master_path: str | None = "hls/test/master.m3u8",
    published_at: datetime | None = None,
    view_count: int = 0,
    like_count: int = 0,
    comment_count: int = 0,
) -> Video:
    video = Video(
        owner_id=owner.id,
        storage_path=f"raw/{uuid4()}/source.mp4",
        mime_type="video/mp4",
        size_bytes=1024,
        status=status,
        visibility=visibility,
        hls_master_path=hls_master_path,
        video_duration_ms=10_000,
        published_at=published_at or datetime.now(timezone.utc),
        view_count=view_count,
        like_count=like_count,
        comment_count=comment_count,
    )
    db_session.add(video)
    await db_session.commit()
    await db_session.refresh(video)
    return video


@pytest.mark.asyncio
async def test_feed_index_sync_trim_preserve_counters_and_remove(
    db_session: AsyncSession,
    fake_redis: FakeRedisClient,
):
    owner = await _create_user(db_session, "idx")
    label = Label(name="Sports", slug="sports")
    db_session.add(label)
    await db_session.commit()
    await db_session.refresh(label)

    index_service = VideoFeedIndexService(RedisService(fake_redis))

    # Sync 105 video để kiểm tra trim videos:latest (100) và label:videos (50)
    now = datetime.now(timezone.utc)
    videos: list[Video] = []
    for i in range(LATEST_VIDEO_INDEX_MAX_ITEMS + 5):
        video = Video(
            id=uuid4(),
            owner_id=owner.id,
            storage_path=f"raw/{uuid4()}/source.mp4",
            mime_type="video/mp4",
            size_bytes=1024,
            status=VideoStatus.PUBLISHED,
            visibility=VideoVisibility.PUBLIC,
            hls_master_path=f"hls/{i}/master.m3u8",
            video_duration_ms=10_000,
            created_at=now + timedelta(seconds=i),
            published_at=now + timedelta(seconds=i),
            view_count=10,
            like_count=2,
            comment_count=1,
        )
        videos.append(video)
        await index_service.sync_video(video, [label])

    latest = await fake_redis.zrange("videos:latest", 0, -1)
    label_videos = await fake_redis.zrange(f"label:videos:{label.id}", 0, -1)
    assert len(latest) == LATEST_VIDEO_INDEX_MAX_ITEMS
    assert len(label_videos) == VIDEO_LABEL_INDEX_MAX_ITEMS
    assert str(videos[-1].id) in latest
    assert str(videos[0].id) not in latest

    # hsetnx giữ nguyên counter đã tăng trong Redis khi re-sync
    newest = videos[-1]
    await fake_redis.hset(f"video:stats:{newest.id}", "view", "99")
    await index_service.sync_video(newest, [label])
    assert await fake_redis.hget(f"video:stats:{newest.id}", "view") == "99"

    # Chuyển video sang không visible -> bị gỡ khỏi index
    newest.visibility = VideoVisibility.PRIVATE
    await index_service.sync_video(newest, [label])
    assert str(newest.id) not in await fake_redis.zrange("videos:latest", 0, -1)
    assert str(newest.id) not in await fake_redis.zrange(
        f"label:videos:{label.id}", 0, -1
    )

    # remove_label gỡ khỏi trending, user:labels, label:videos và video:stats.labels
    await fake_redis.zadd("trending:labels", {str(label.id): 12.0})
    await fake_redis.zadd(f"user:labels:{owner.id}", {str(label.id): 8.0})
    await index_service.remove_label(label.id)
    assert await fake_redis.zrange("trending:labels", 0, -1) == []
    assert await fake_redis.zrange(f"user:labels:{owner.id}", 0, -1) == []
    assert await fake_redis.zrange(f"label:videos:{label.id}", 0, -1) == []

    # Redis error được nuốt an toàn
    fake_redis.fail_error = RedisError("boom")
    await index_service.sync_video(newest, [label])
    await index_service.remove_video(newest.id)
    await index_service.remove_label(label.id)


@pytest.mark.asyncio
async def test_tracking_service_dedup_seen_limit_and_redis_errors(
    fake_redis: FakeRedisClient,
):
    service = VideoTrackingService(RedisService(fake_redis))
    user_id = uuid4()
    owner_id = uuid4()

    # Ghi 205 VIEW -> user:seen bị giới hạn 200 items
    video_ids = [uuid4() for _ in range(USER_SEEN_MAX_ITEMS + 5)]
    for vid in video_ids:
        accepted = await service.record_event(
            user_id=user_id,
            video_id=vid,
            action_type=VideoTrackingActionType.VIEW,
            watch_time=5_000,
        )
        assert accepted is True

    seen = await fake_redis.zrange(f"user:seen:{user_id}", 0, -1)
    assert len(seen) == USER_SEEN_MAX_ITEMS

    # find_recent_video_by_owner trả về video gần nhất thuộc owner_id
    target_video = video_ids[-10]
    await fake_redis.hset(f"video:stats:{target_video}", "owner_id", str(owner_id))
    found = await service.find_recent_video_by_owner(user_id, owner_id)
    assert found == target_video
    assert await service.find_recent_video_by_owner(user_id, uuid4()) is None

    # RedisError: VIEW raise, LIKE/COMMENT/FOLLOW log và trả False
    fake_redis.fail_error = RedisError("redis down")
    with pytest.raises(RedisError):
        await service.record_event(
            user_id=user_id,
            video_id=target_video,
            action_type=VideoTrackingActionType.VIEW,
        )
    assert (
        await service.record_event(
            user_id=user_id,
            video_id=target_video,
            action_type=VideoTrackingActionType.LIKE,
        )
        is False
    )
    assert await service.find_recent_video_by_owner(user_id, owner_id) is None


@pytest.mark.asyncio
async def test_tracking_flush_service_inserts_dedups_and_discards_invalid(
    db_session: AsyncSession,
    fake_redis: FakeRedisClient,
):
    owner = await _create_user(db_session, "flush_owner")
    viewer = await _create_user(db_session, "flush_viewer")
    video = await _create_video(db_session, owner, view_count=5)

    flush_service = VideoTrackingFlushService(db_session, RedisService(fake_redis))

    # Hàng đợi rỗng -> 0
    assert await flush_service.flush() == 0

    now_iso = datetime.now(timezone.utc).isoformat()
    dup_event_id = str(uuid4())
    short_view_id = str(uuid4())
    like_event_id = str(uuid4())
    follow_none_id = str(uuid4())

    valid_events = [
        {
            "event_id": dup_event_id,
            "user_id": str(viewer.id),
            "video_id": str(video.id),
            "action_type": "VIEW",
            "watch_time": 6_000,
            "replay_count": 1,
            "created_at": now_iso,
            "qualified_view": True,
        },
        {
            "event_id": short_view_id,
            "user_id": str(viewer.id),
            "video_id": str(video.id),
            "action_type": "VIEW",
            "watch_time": 1_000,
            "replay_count": 0,
            "created_at": now_iso,
            "qualified_view": False,
        },
        {
            "event_id": like_event_id,
            "user_id": str(viewer.id),
            "video_id": str(video.id),
            "action_type": "LIKE",
            "watch_time": 0,
            "replay_count": 0,
            "created_at": now_iso,
            "qualified_view": True,
        },
        {
            "event_id": follow_none_id,
            "user_id": str(viewer.id),
            "video_id": None,
            "action_type": "FOLLOW",
            "watch_time": 0,
            "replay_count": 0,
            "created_at": now_iso,
            "qualified_view": True,
        },
    ]

    # Mô phỏng event lỗi nằm sẵn trong tracking:processing (crash recovery)
    await fake_redis.lpush("tracking:processing", "not-json")
    for event in valid_events:
        await fake_redis.lpush("tracking:events", json.dumps(event))

    # Thêm một bản sao của dup_event_id vào queue để test dedup
    await fake_redis.lpush("tracking:events", json.dumps(valid_events[0]))

    processed = await flush_service.flush(batch_size=10)
    assert processed == 6
    assert await fake_redis.lrange("tracking:events", 0, -1) == []
    assert await fake_redis.lrange("tracking:processing", 0, -1) == []

    logs = (await db_session.execute(select(VideoTrackingLog))).scalars().all()
    assert len(logs) == 4

    await db_session.refresh(video)
    # Chỉ 1 qualified VIEW mới được cộng (5 -> 6), duplicate và short VIEW không cộng
    assert video.view_count == 6


@pytest.mark.asyncio
async def test_decay_trending_labels_and_feed_helpers(fake_redis: FakeRedisClient):
    await fake_redis.zadd(
        "trending:labels",
        {
            "keep": 10.0,
            "remove": 0.1,  # 0.1 * 0.9 = 0.09 < 0.1 -> bị xóa
        },
    )
    updated = await decay_trending_labels(RedisService(fake_redis))
    assert updated == 2
    remaining = dict(
        await fake_redis.zrange("trending:labels", 0, -1, withscores=True)
    )
    assert remaining == {"keep": pytest.approx(9.0)}

    # Test _unique_candidates, _select_candidates, _interleave
    unique = VideoFeedService._unique_candidates(
        ["a", "b", "a", "c", "d"],
        seen_video_ids={"b"},
        limit=2,
    )
    assert unique == ["a", "c"]

    selected = VideoFeedService._select_candidates(
        {
            "interest": ["i1", "i2", "i3"],
            "trending": ["t1"],
            "latest": ["l1", "l2", "l3", "l4"],
        },
        limit=6,
    )
    total_selected = [v for items in selected.values() for v in items]
    assert len(total_selected) == 6
    assert len(set(total_selected)) == 6

    interleaved = VideoFeedService._interleave(
        {
            "interest": ["i1", "i2"],
            "trending": ["t1"],
            "latest": ["l1", "l2"],
        }
    )
    assert interleaved == ["i1", "t1", "l1", "i2", "l2"]

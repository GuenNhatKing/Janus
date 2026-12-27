import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4

import pytest
from conftest import FakeRedisClient
from helpers import (
    ADMIN_PREFIX,
    USER_PREFIX,
    VIDEO_PREFIX,
    create_video_id,
    make_user_data,
    register_and_login,
    set_user_role,
)
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    UserRole,
    VideoStatus,
    VideoTrackingActionType,
    VideoVisibility,
)
from app.core.security import decode_token
from app.models.label import Label
from app.models.video import Video
from app.models.video_label import VideoLabel
from app.services.redis_services import RedisService
from app.services.video_tracking_services import VideoFeedIndexService

OWNER_DATA = make_user_data("ownertrack", "ownertrack@example.com", "Owner Track")
VIEWER_DATA = make_user_data("viewertrack", "viewertrack@example.com", "Viewer Track")
ADMIN_DATA = make_user_data("admintrack", "admintrack@example.com", "Admin Track")


async def _publish_and_index_video(
    db_session: AsyncSession,
    fake_redis: FakeRedisClient,
    video_id: UUID,
    *,
    labels: list[Label] | None = None,
    duration_ms: int = 10_000,
    visibility: VideoVisibility = VideoVisibility.PUBLIC,
    published_at: datetime | None = None,
    hls_master_path: str | None = None,
) -> Video:
    video = await db_session.get(Video, video_id)
    assert video is not None
    video.status = VideoStatus.PUBLISHED
    video.visibility = visibility
    video.video_duration_ms = duration_ms
    video.published_at = published_at or datetime.now(timezone.utc)
    video.hls_master_path = hls_master_path or f"hls/{video_id}/master.m3u8"

    if labels:
        for label in labels:
            db_session.add(VideoLabel(video_id=video.id, label_id=label.id))

    await db_session.commit()
    await db_session.refresh(video)

    index_service = VideoFeedIndexService(RedisService(fake_redis))
    await index_service.sync_video(video, labels or [])
    return video


async def _create_label(db_session: AsyncSession, name: str, slug: str) -> Label:
    label = Label(name=name, slug=slug)
    db_session.add(label)
    await db_session.commit()
    await db_session.refresh(label)
    return label


@pytest.mark.asyncio
async def test_track_video_view_validation_and_access(
    client: AsyncClient,
    db_session: AsyncSession,
    fake_redis: FakeRedisClient,
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    viewer_headers, _ = await register_and_login(client, db_session, VIEWER_DATA)
    video_id = await create_video_id(client, owner_headers, caption="Draft video")

    # Chưa đăng nhập -> 401
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/view",
            json={"event_id": str(uuid4()), "watch_time": 1000},
        )
    ).status_code == 401

    # Payload không hợp lệ -> 422
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/view",
            json={"event_id": str(uuid4()), "watch_time": -1},
            headers=owner_headers,
        )
    ).status_code == 422
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/view",
            json={
                "event_id": str(uuid4()),
                "watch_time": 1000,
                "replay_count": -1,
            },
            headers=owner_headers,
        )
    ).status_code == 422
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/view",
            json={
                "event_id": str(uuid4()),
                "watch_time": 1000,
                "extra_field": True,
            },
            headers=owner_headers,
        )
    ).status_code == 422

    # Video chưa tồn tại -> 404
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{uuid4()}/view",
            json={"event_id": str(uuid4()), "watch_time": 1000},
            headers=viewer_headers,
        )
    ).status_code == 404

    # Video chưa PUBLISHED -> 409
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/view",
            json={"event_id": str(uuid4()), "watch_time": 1000},
            headers=owner_headers,
        )
    ).status_code == 409

    # Video PUBLISHED nhưng chưa có video_duration_ms -> 409
    video = await db_session.get(Video, video_id)
    video.status = VideoStatus.PUBLISHED
    video.published_at = datetime.now(timezone.utc)
    video.video_duration_ms = 0
    await db_session.commit()
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/view",
            json={"event_id": str(uuid4()), "watch_time": 1000},
            headers=owner_headers,
        )
    ).status_code == 409

    # Video PRIVATE của người khác -> 403/404
    await _publish_and_index_video(
        db_session,
        fake_redis,
        video_id,
        visibility=VideoVisibility.PRIVATE,
        duration_ms=10_000,
    )
    res_private = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/view",
        json={"event_id": str(uuid4()), "watch_time": 5000},
        headers=viewer_headers,
    )
    assert res_private.status_code in (403, 404)


@pytest.mark.asyncio
async def test_track_video_view_qualified_unqualified_and_dedup(
    client: AsyncClient,
    db_session: AsyncSession,
    fake_redis: FakeRedisClient,
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    viewer_headers, viewer_id = await register_and_login(
        client, db_session, VIEWER_DATA
    )
    label = await _create_label(db_session, "Music", "music")
    video_id = await create_video_id(client, owner_headers, caption="Music video")
    await _publish_and_index_video(
        db_session,
        fake_redis,
        video_id,
        labels=[label],
        duration_ms=10_000,
    )

    # Watch time < 30% duration -> accepted=True, qualified_view=False
    short_event_id = str(uuid4())
    res_short = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/view",
        json={
            "event_id": short_event_id,
            "watch_time": 2_999,
            "replay_count": 2,
        },
        headers=viewer_headers,
    )
    assert res_short.status_code == 200
    assert res_short.json() == {"accepted": True, "qualified_view": False}

    # Vẫn ghi vào user:seen và tracking:events, nhưng không tăng stats / score
    assert str(video_id) in await fake_redis.zrange(f"user:seen:{viewer_id}", 0, -1)
    assert await fake_redis.hget(f"video:stats:{video_id}", "view") == "0"
    assert await fake_redis.hget(f"video:stats:{video_id}", "replay") == "0"
    assert await fake_redis.zrange(f"user:labels:{viewer_id}", 0, -1) == []

    # Watch time >= 30% duration -> qualified_view=True, tăng view, replay, label score
    qualified_event_id = str(uuid4())
    res_qualified = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/view",
        json={
            "event_id": qualified_event_id,
            "watch_time": 3_000,
            "replay_count": 2,
        },
        headers=viewer_headers,
    )
    assert res_qualified.status_code == 200
    assert res_qualified.json() == {"accepted": True, "qualified_view": True}

    assert await fake_redis.hget(f"video:stats:{video_id}", "view") == "1"
    assert await fake_redis.hget(f"video:stats:{video_id}", "replay") == "2"
    # VIEW (1) + replay_count (2) = 3
    user_label_scores = dict(
        await fake_redis.zrange(f"user:labels:{viewer_id}", 0, -1, withscores=True)
    )
    trending_scores = dict(
        await fake_redis.zrange("trending:labels", 0, -1, withscores=True)
    )
    assert user_label_scores[str(label.id)] == 3.0
    assert trending_scores[str(label.id)] == 3.0

    # Gửi lại cùng event_id -> accepted=False, không double count
    res_dup = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/view",
        json={
            "event_id": qualified_event_id,
            "watch_time": 3_000,
            "replay_count": 2,
        },
        headers=viewer_headers,
    )
    assert res_dup.status_code == 200
    assert res_dup.json() == {"accepted": False, "qualified_view": True}
    assert await fake_redis.hget(f"video:stats:{video_id}", "view") == "1"
    assert len(await fake_redis.lrange("tracking:events", 0, -1)) == 2


@pytest.mark.asyncio
async def test_like_comment_and_follow_tracking_events(
    client: AsyncClient,
    db_session: AsyncSession,
    fake_redis: FakeRedisClient,
):
    owner_headers, owner_id = await register_and_login(client, db_session, OWNER_DATA)
    viewer_headers, viewer_id = await register_and_login(
        client, db_session, VIEWER_DATA
    )
    label = await _create_label(db_session, "Coding", "coding")
    video_id = await create_video_id(client, owner_headers, caption="Coding video")
    other_video_id = await create_video_id(
        client, owner_headers, caption="Private coding video"
    )
    await _publish_and_index_video(
        db_session, fake_redis, video_id, labels=[label], duration_ms=10_000
    )
    await _publish_and_index_video(
        db_session,
        fake_redis,
        other_video_id,
        labels=[label],
        visibility=VideoVisibility.PRIVATE,
        duration_ms=10_000,
    )

    # Like -> +3 điểm
    assert (
        await client.put(f"{VIDEO_PREFIX}/{video_id}/like", headers=viewer_headers)
    ).status_code in (200, 204)
    # Comment -> +5 điểm
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments",
            json={"content": "Hay qua!"},
            headers=viewer_headers,
        )
    ).status_code == 201

    # Follow với source_video_id không hợp lệ (PRIVATE) -> 404
    assert (
        await client.put(
            f"{USER_PREFIX}/{owner_id}/follow",
            json={"source_video_id": str(other_video_id)},
            headers=viewer_headers,
        )
    ).status_code == 404

    # Follow với extra field -> 422
    assert (
        await client.put(
            f"{USER_PREFIX}/{owner_id}/follow",
            json={"source_video_id": str(video_id), "unexpected": 1},
            headers=viewer_headers,
        )
    ).status_code == 422

    # Follow với source_video_id hợp lệ -> +8 điểm
    assert (
        await client.put(
            f"{USER_PREFIX}/{owner_id}/follow",
            json={"source_video_id": str(video_id)},
            headers=viewer_headers,
        )
    ).status_code == 204

    assert await fake_redis.hget(f"video:stats:{video_id}", "like") == "1"
    assert await fake_redis.hget(f"video:stats:{video_id}", "comment") == "1"
    assert await fake_redis.hget(f"video:stats:{video_id}", "follow") == "1"

    user_scores = dict(
        await fake_redis.zrange(f"user:labels:{viewer_id}", 0, -1, withscores=True)
    )
    assert user_scores[str(label.id)] == 16.0  # 3 + 5 + 8

    raw_events = await fake_redis.lrange("tracking:events", 0, -1)
    actions = {json.loads(item)["action_type"] for item in raw_events}
    assert actions == {
        VideoTrackingActionType.LIKE.value,
        VideoTrackingActionType.COMMENT.value,
        VideoTrackingActionType.FOLLOW.value,
    }


@pytest.mark.asyncio
async def test_follow_auto_resolves_recent_source_video_from_seen(
    client: AsyncClient,
    db_session: AsyncSession,
    fake_redis: FakeRedisClient,
):
    owner_headers, owner_id = await register_and_login(client, db_session, OWNER_DATA)
    viewer_headers, viewer_id = await register_and_login(
        client, db_session, VIEWER_DATA
    )
    label = await _create_label(db_session, "Travel", "travel")
    video_id = await create_video_id(client, owner_headers, caption="Travel vlog")
    await _publish_and_index_video(
        db_session, fake_redis, video_id, labels=[label], duration_ms=10_000
    )

    # Viewer xem video trước
    res_view = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/view",
        json={"event_id": str(uuid4()), "watch_time": 4_000},
        headers=viewer_headers,
    )
    assert res_view.status_code == 200

    # Follow không truyền body -> tự tìm source_video_id từ user:seen
    res_follow = await client.put(
        f"{USER_PREFIX}/{owner_id}/follow",
        headers=viewer_headers,
    )
    assert res_follow.status_code == 204

    events = [
        json.loads(item) for item in await fake_redis.lrange("tracking:events", 0, -1)
    ]
    follow_events = [
        e for e in events if e["action_type"] == VideoTrackingActionType.FOLLOW.value
    ]
    assert len(follow_events) == 1
    assert follow_events[0]["video_id"] == str(video_id)
    assert await fake_redis.hget(f"video:stats:{video_id}", "follow") == "1"

    # Kiểm tra user chưa xem video nào vẫn follow được và ghi video_id=None
    _, second_owner_id = await register_and_login(client, db_session, ADMIN_DATA)
    res_follow_none = await client.put(
        f"{USER_PREFIX}/{second_owner_id}/follow",
        headers=viewer_headers,
    )
    assert res_follow_none.status_code == 204
    events_after = [
        json.loads(item) for item in await fake_redis.lrange("tracking:events", 0, -1)
    ]
    latest_follow = events_after[0]
    assert latest_follow["action_type"] == VideoTrackingActionType.FOLLOW.value
    assert latest_follow["video_id"] is None
    assert latest_follow["user_id"] == viewer_id


@pytest.mark.asyncio
async def test_video_feed_cold_start_personalization_and_filtering(
    client: AsyncClient,
    db_session: AsyncSession,
    fake_redis: FakeRedisClient,
):
    # Chưa đăng nhập -> 401
    assert (await client.get(f"{VIDEO_PREFIX}/feed")).status_code == 401

    owner_headers, owner_id = await register_and_login(client, db_session, OWNER_DATA)
    viewer_headers, viewer_id = await register_and_login(
        client, db_session, VIEWER_DATA
    )

    # limit không hợp lệ -> 422
    assert (
        await client.get(
            f"{VIDEO_PREFIX}/feed", params={"limit": 0}, headers=viewer_headers
        )
    ).status_code == 422
    assert (
        await client.get(
            f"{VIDEO_PREFIX}/feed", params={"limit": 21}, headers=viewer_headers
        )
    ).status_code == 422

    # Feed rỗng khi chưa có video
    res_empty = await client.get(f"{VIDEO_PREFIX}/feed", headers=viewer_headers)
    assert res_empty.status_code == 200
    assert res_empty.json() == {"items": []}

    label_tech = await _create_label(db_session, "Tech", "tech")
    label_food = await _create_label(db_session, "Food", "food")

    now = datetime.now(timezone.utc)
    tech_video_1 = await create_video_id(client, owner_headers, caption="Tech 1")
    tech_video_2 = await create_video_id(client, owner_headers, caption="Tech 2")
    food_video = await create_video_id(client, owner_headers, caption="Food 1")
    await _publish_and_index_video(
        db_session,
        fake_redis,
        tech_video_1,
        labels=[label_tech],
        published_at=now - timedelta(hours=1),
    )
    await _publish_and_index_video(
        db_session,
        fake_redis,
        tech_video_2,
        labels=[label_tech],
        published_at=now - timedelta(hours=2),
    )
    await _publish_and_index_video(
        db_session,
        fake_redis,
        food_video,
        labels=[label_food],
        published_at=now - timedelta(minutes=10),
    )

    # Cold start trả đủ 3 video kèm owner, labels, playback_url hợp lệ
    res_cold = await client.get(
        f"{VIDEO_PREFIX}/feed", params={"limit": 10}, headers=viewer_headers
    )
    assert res_cold.status_code == 200
    items = res_cold.json()["items"]
    assert {item["id"] for item in items} == {
        str(tech_video_1),
        str(tech_video_2),
        str(food_video),
    }

    sample = items[0]
    assert sample["owner"]["id"] == owner_id
    assert sample["owner"]["username"] == OWNER_DATA["username"]
    assert sample["playback_expires_in"] > 0
    parsed_url = urlparse(sample["playback_url"])
    assert parsed_url.path == f"/api/v1/videos/{sample['id']}/hls/master.m3u8"
    token = parse_qs(parsed_url.query)["token"][0]
    decoded = decode_token(token)
    assert decoded["sub"] == viewer_id
    assert decoded["video_id"] == sample["id"]

    # Viewer xem tech_video_1 -> sẽ bị loại khỏi feed tiếp theo (user:seen)
    await client.post(
        f"{VIDEO_PREFIX}/{tech_video_1}/view",
        json={"event_id": str(uuid4()), "watch_time": 5_000},
        headers=viewer_headers,
    )
    res_after_seen = await client.get(
        f"{VIDEO_PREFIX}/feed", params={"limit": 10}, headers=viewer_headers
    )
    assert res_after_seen.status_code == 200
    seen_ids = {item["id"] for item in res_after_seen.json()["items"]}
    assert str(tech_video_1) not in seen_ids
    assert seen_ids == {str(tech_video_2), str(food_video)}

    # Chuyển food_video sang PRIVATE trong DB -> get_feed_rows tự loại bỏ
    food_model = await db_session.get(Video, food_video)
    food_model.visibility = VideoVisibility.PRIVATE
    await db_session.commit()

    res_after_private = await client.get(
        f"{VIDEO_PREFIX}/feed", params={"limit": 10}, headers=viewer_headers
    )
    assert [item["id"] for item in res_after_private.json()["items"]] == [
        str(tech_video_2)
    ]


@pytest.mark.asyncio
async def test_feed_index_updates_on_video_and_label_changes(
    client: AsyncClient,
    db_session: AsyncSession,
    fake_redis: FakeRedisClient,
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)

    label_a = await _create_label(db_session, "Alpha", "alpha")
    label_b = await _create_label(db_session, "Beta", "beta")
    video_id = await create_video_id(client, owner_headers, caption="Lifecycle")
    await _publish_and_index_video(
        db_session, fake_redis, video_id, labels=[label_a], duration_ms=10_000
    )

    assert str(video_id) in await fake_redis.zrange("videos:latest", 0, -1)
    assert str(video_id) in await fake_redis.zrange(f"label:videos:{label_a.id}", 0, -1)

    # Cập nhật label video: A -> B
    res_labels = await client.put(
        f"{VIDEO_PREFIX}/{video_id}/labels",
        json={"label_ids": [str(label_b.id)]},
        headers=owner_headers,
    )
    assert res_labels.status_code == 200
    assert str(video_id) not in await fake_redis.zrange(
        f"label:videos:{label_a.id}", 0, -1
    )
    assert str(video_id) in await fake_redis.zrange(f"label:videos:{label_b.id}", 0, -1)

    # Admin xóa label B -> xóa khỏi trending, label:videos, video:stats.labels
    await fake_redis.zadd("trending:labels", {str(label_b.id): 5.0})
    res_del_label = await client.delete(
        f"{ADMIN_PREFIX}/labels/{label_b.id}", headers=admin_headers
    )
    assert res_del_label.status_code == 204
    assert str(label_b.id) not in await fake_redis.zrange("trending:labels", 0, -1)
    assert await fake_redis.zrange(f"label:videos:{label_b.id}", 0, -1) == []
    assert json.loads(await fake_redis.hget(f"video:stats:{video_id}", "labels")) == []

    # Owner cập nhật visibility -> PRIVATE -> bị gỡ khỏi videos:latest
    res_priv = await client.patch(
        f"{VIDEO_PREFIX}/{video_id}",
        json={"visibility": VideoVisibility.PRIVATE.value},
        headers=owner_headers,
    )
    assert res_priv.status_code == 200
    assert str(video_id) not in await fake_redis.zrange("videos:latest", 0, -1)

    # Admin xóa video -> gỡ sạch video:stats:{id}
    res_del_video = await client.delete(
        f"{ADMIN_PREFIX}/videos/{video_id}", headers=admin_headers
    )
    assert res_del_video.status_code == 200
    assert await fake_redis.hgetall(f"video:stats:{video_id}") == {}


@pytest.mark.asyncio
async def test_owner_self_interactions_do_not_record_tracking_points(
    client: AsyncClient,
    db_session: AsyncSession,
    fake_redis: FakeRedisClient,
):
    owner_headers, owner_id = await register_and_login(client, db_session, OWNER_DATA)
    label = await _create_label(db_session, "SelfTrack", "self-track")
    video_id = await create_video_id(client, owner_headers, caption="Own video")
    await _publish_and_index_video(
        db_session, fake_redis, video_id, labels=[label], duration_ms=10_000
    )

    res_view = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/view",
        json={
            "event_id": str(uuid4()),
            "watch_time": 8_000,
            "replay_count": 3,
        },
        headers=owner_headers,
    )
    assert res_view.status_code == 200
    assert res_view.json() == {"accepted": False, "qualified_view": False}

    res_like = await client.put(
        f"{VIDEO_PREFIX}/{video_id}/like", headers=owner_headers
    )
    assert res_like.status_code in (200, 204)

    res_comment = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/comments",
        json={"content": "Tu binh luan video minh"},
        headers=owner_headers,
    )
    assert res_comment.status_code == 201

    video_db = await db_session.get(Video, video_id)
    assert video_db is not None
    await db_session.refresh(video_db)
    assert video_db.like_count == 1
    assert video_db.comment_count == 1

    assert await fake_redis.hget(f"video:stats:{video_id}", "view") == "0"
    assert await fake_redis.hget(f"video:stats:{video_id}", "replay") == "0"
    assert await fake_redis.hget(f"video:stats:{video_id}", "like") == "0"
    assert await fake_redis.hget(f"video:stats:{video_id}", "comment") == "0"
    assert await fake_redis.zrange(f"user:labels:{owner_id}", 0, -1) == []
    assert await fake_redis.zrange("trending:labels", 0, -1) == []
    assert await fake_redis.lrange("tracking:events", 0, -1) == []

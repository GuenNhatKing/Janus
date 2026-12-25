from datetime import datetime, timezone
from uuid import UUID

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
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import NotificationCategory, NotificationType, UserRole, VideoStatus
from app.models.notification import Notification
from app.models.video import Video
from app.schemas.notification import (
    NotificationListResponse,
    NotificationMessageResponse,
    NotificationResponse,
    NotificationUnreadStatusResponse,
)

NOTIF_PREFIX = "/api/v1/notifications"


@pytest.mark.asyncio
async def test_video_like_aggregation_and_self_like_ignored(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    owner_headers, owner_id = await register_and_login(
        client,
        db_session,
        make_user_data("ownerntf", "ownerntf@example.com", "Owner N"),
    )
    u1_headers, _ = await register_and_login(
        client,
        db_session,
        make_user_data("likerone", "liker1@example.com", "Nguyễn Văn A"),
    )
    u2_headers, _ = await register_and_login(
        client,
        db_session,
        make_user_data("likertwo", "liker2@example.com", "Trần Thị B"),
    )
    u3_headers, _ = await register_and_login(
        client,
        db_session,
        make_user_data("likerthree", "liker3@example.com", "Lê Văn C"),
    )

    video_id = await create_video_id(client, owner_headers, caption="Demo Like")
    video = await db_session.get(Video, video_id)
    video.status = VideoStatus.PUBLISHED
    video.published_at = datetime.now(timezone.utc)
    await db_session.commit()

    # Chủ video tự thích -> không tạo thông báo
    assert (
        await client.put(f"{VIDEO_PREFIX}/{video_id}/like", headers=owner_headers)
    ).status_code == 200
    rows = (
        (
            await db_session.execute(
                select(Notification).where(Notification.recipient_id == UUID(owner_id))
            )
        )
        .scalars()
        .all()
    )
    assert rows == []

    # Người 1 thích
    assert (
        await client.put(f"{VIDEO_PREFIX}/{video_id}/like", headers=u1_headers)
    ).status_code == 200
    # Đánh dấu đã đọc
    res_list = await client.get(f"{NOTIF_PREFIX}/", headers=owner_headers)
    assert res_list.status_code == 200
    notif_id = res_list.json()["items"][0]["id"]
    assert (
        await client.patch(f"{NOTIF_PREFIX}/{notif_id}/read", headers=owner_headers)
    ).status_code == 200

    # Người 2 & 3 thích -> gộp chung trên ĐÚNG 1 dòng và đặt lại chưa đọc
    assert (
        await client.put(f"{VIDEO_PREFIX}/{video_id}/like", headers=u2_headers)
    ).status_code == 200
    assert (
        await client.put(f"{VIDEO_PREFIX}/{video_id}/like", headers=u3_headers)
    ).status_code == 200

    rows = (
        (
            await db_session.execute(
                select(Notification).where(Notification.recipient_id == UUID(owner_id))
            )
        )
        .scalars()
        .all()
    )
    assert len(rows) == 1
    assert rows[0].id == UUID(notif_id)
    assert rows[0].type == NotificationType.VIDEO_LIKED
    assert rows[0].actor_count == 3
    assert rows[0].is_read is False
    assert "và 2 người khác đã thích video của bạn (3 lượt thích)" in rows[0].message


@pytest.mark.asyncio
async def test_notification_redis_polling_cache_avoids_db_reads(
    client: AsyncClient,
    db_session: AsyncSession,
    fake_redis: FakeRedisClient,
) -> None:
    owner_headers, owner_id = await register_and_login(
        client,
        db_session,
        make_user_data("pollowner", "poll@example.com", "Poll Owner"),
    )
    follower_headers, _ = await register_and_login(
        client,
        db_session,
        make_user_data("pollfoll", "pollf@example.com", "Poll Follower"),
    )

    # Chưa đăng nhập -> 401
    assert (await client.get(f"{NOTIF_PREFIX}/unread-status")).status_code == 401

    # Lần đầu -> cache miss -> đọc DB (=0) và ghi Redis
    res_1 = await client.get(f"{NOTIF_PREFIX}/unread-status", headers=owner_headers)
    assert res_1.status_code == 200
    body_1 = res_1.json()
    assert set(body_1.keys()) == set(
        NotificationUnreadStatusResponse.model_fields.keys()
    )
    assert body_1 == {"unread_count": 0, "version": 1, "has_changes": True}

    # Polling lại với since_version=1 -> has_changes=False
    res_2 = await client.get(
        f"{NOTIF_PREFIX}/unread-status",
        params={"since_version": 1},
        headers=owner_headers,
    )
    assert res_2.status_code == 200
    assert res_2.json() == {"unread_count": 0, "version": 1, "has_changes": False}

    # Follow tạo thông báo & đồng bộ Redis
    assert (
        await client.put(f"{USER_PREFIX}/{owner_id}/follow", headers=follower_headers)
    ).status_code == 204

    res_3 = await client.get(
        f"{NOTIF_PREFIX}/unread-status",
        params={"since_version": 1},
        headers=owner_headers,
    )
    assert res_3.status_code == 200
    assert res_3.json()["unread_count"] == 1
    assert res_3.json()["version"] == 2
    assert res_3.json()["has_changes"] is True

    # Xóa trực tiếp trong DB không qua Redis để chứng minh đọc từ cache
    await db_session.execute(
        delete(Notification).where(Notification.recipient_id == UUID(owner_id))
    )
    await db_session.commit()
    res_cached = await client.get(
        f"{NOTIF_PREFIX}/unread-status",
        params={"since_version": 2},
        headers=owner_headers,
    )
    assert res_cached.status_code == 200
    assert res_cached.json() == {
        "unread_count": 1,
        "version": 2,
        "has_changes": False,
    }


@pytest.mark.asyncio
async def test_notification_endpoints_contracts_and_admin_delete_trigger(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    owner_headers, owner_id = await register_and_login(
        client, db_session, make_user_data("ntfuser", "ntfuser@example.com", "Owner")
    )
    other_headers, _ = await register_and_login(
        client, db_session, make_user_data("ntfother", "ntfother@example.com", "Other")
    )
    admin_headers, admin_id = await register_and_login(
        client, db_session, make_user_data("ntfadmin", "ntfadmin@example.com", "Admin")
    )
    await set_user_role(db_session, admin_id, UserRole.ADMIN)

    video_id = await create_video_id(client, owner_headers, caption="Admin Delete Test")
    video = await db_session.get(Video, video_id)
    video.status = VideoStatus.PUBLISHED
    video.published_at = datetime.now(timezone.utc)
    await db_session.commit()

    # Comment tạo thông báo VIDEO_COMMENTED
    res_comment = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/comments",
        json={"content": "Bình luận thử nghiệm"},
        headers=other_headers,
    )
    assert res_comment.status_code == 201

    # Admin xóa video tạo thông báo VIDEO_DELETED
    res_del = await client.delete(
        f"{ADMIN_PREFIX}/videos/{video_id}", headers=admin_headers
    )
    assert res_del.status_code == 200

    res_list = await client.get(f"{NOTIF_PREFIX}/", headers=owner_headers)
    assert res_list.status_code == 200
    list_body = res_list.json()
    assert set(list_body.keys()) == set(NotificationListResponse.model_fields.keys())
    assert list_body["total"] == 2
    assert list_body["unread_count"] == 2
    assert set(list_body["items"][0].keys()) == set(
        NotificationResponse.model_fields.keys()
    )

    types = {item["type"] for item in list_body["items"]}
    assert types == {
        NotificationType.VIDEO_COMMENTED.value,
        NotificationType.VIDEO_DELETED.value,
    }

    # Filter theo category
    res_filtered = await client.get(
        f"{NOTIF_PREFIX}/",
        params={"category": NotificationCategory.MODERATION_AND_VIOLATION.value},
        headers=owner_headers,
    )
    assert res_filtered.status_code == 200
    assert res_filtered.json()["total"] == 1
    assert (
        res_filtered.json()["items"][0]["type"]
        == NotificationType.VIDEO_DELETED.value
    )

    # Mark all read
    res_read_all = await client.patch(
        f"{NOTIF_PREFIX}/read-all", headers=owner_headers
    )
    assert res_read_all.status_code == 200
    assert set(res_read_all.json().keys()) == set(
        NotificationMessageResponse.model_fields.keys()
    )
    assert res_read_all.json()["unread_count"] == 0

    # Delete 1 notification
    first_id = list_body["items"][0]["id"]
    res_delete = await client.delete(
        f"{NOTIF_PREFIX}/{first_id}", headers=owner_headers
    )
    assert res_delete.status_code == 200
    assert set(res_delete.json().keys()) == set(
        NotificationMessageResponse.model_fields.keys()
    )

    # User khác không thể đọc/xóa thông báo của owner -> 404
    second_id = list_body["items"][1]["id"]
    assert (
        await client.patch(f"{NOTIF_PREFIX}/{second_id}/read", headers=other_headers)
    ).status_code == 404
    assert (
        await client.delete(f"{NOTIF_PREFIX}/{second_id}", headers=other_headers)
    ).status_code == 404

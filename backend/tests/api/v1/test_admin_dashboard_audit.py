from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from helpers import (
    ADMIN_PREFIX,
    COMMENT_PREFIX,
    MOD_USER_PREFIX,
    MOD_VIDEO_PREFIX,
    VIDEO_PREFIX,
    create_video_id,
    make_user_data,
    register_and_login,
    set_user_role,
    set_video_status,
)
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    AIModerationCategory,
    AIModerationStatus,
    AuditAction,
    AuditTargetType,
    ModerationStatus,
    UserRole,
    VideoStatus,
    VideoTrackingActionType,
    VideoViolationType,
)
from app.models.ai_moderation import AIModeration
from app.models.audit_log import AuditLog
from app.models.label import Label
from app.models.moderation_review import ModerationReview
from app.models.user import User
from app.models.user_follow import UserFollow
from app.models.video import Video
from app.models.video_label import VideoLabel
from app.models.video_tracking_log import VideoTrackingLog

ADMIN_DATA = make_user_data("adminuser", "admin@example.com", "Admin User")
SUPER_ADMIN_DATA = make_user_data("superadmin", "super@example.com", "Super Admin")
MOD_DATA = make_user_data("moduser", "mod@example.com", "Mod User")
USER_1_DATA = make_user_data("userone", "user1@example.com", "User One")
USER_2_DATA = make_user_data("usertwo", "user2@example.com", "User Two")


@pytest.mark.asyncio
async def test_admin_dashboard_and_audit_logs_auth_and_permissions(
    client: AsyncClient, db_session: AsyncSession
):
    user_headers, _ = await register_and_login(client, db_session, USER_1_DATA)
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_DATA)
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    super_headers, super_id = await register_and_login(
        client, db_session, SUPER_ADMIN_DATA
    )
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)
    await set_user_role(db_session, super_id, UserRole.SUPER_ADMIN)

    # Chưa đăng nhập -> 401
    assert (await client.get(f"{ADMIN_PREFIX}/dashboard/stats")).status_code == 401
    assert (await client.get(f"{ADMIN_PREFIX}/analytics")).status_code == 401
    assert (await client.get(f"{ADMIN_PREFIX}/audit-logs")).status_code == 401

    # USER và MODERATOR không có quyền admin -> 403
    for headers in (user_headers, mod_headers):
        assert (
            await client.get(f"{ADMIN_PREFIX}/analytics", headers=headers)
        ).status_code == 403
        assert (
            await client.get(f"{ADMIN_PREFIX}/dashboard/stats", headers=headers)
        ).status_code == 403
        assert (
            await client.get(f"{ADMIN_PREFIX}/audit-logs", headers=headers)
        ).status_code == 403

    # ADMIN và SUPER_ADMIN được truy cập -> 200
    for headers in (admin_headers, super_headers):
        assert (
            await client.get(f"{ADMIN_PREFIX}/dashboard/stats", headers=headers)
        ).status_code == 200
        assert (
            await client.get(f"{ADMIN_PREFIX}/audit-logs", headers=headers)
        ).status_code == 200


@pytest.mark.asyncio
async def test_admin_analytics_day_aggregates_video_moderation_and_views(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    admin_headers, admin_id = await register_and_login(
        client,
        db_session,
        ADMIN_DATA,
    )
    owner_headers, owner_id = await register_and_login(client, db_session, USER_1_DATA)
    _, moderator_id = await register_and_login(
        client,
        db_session,
        MOD_DATA,
    )
    _, viewer_id = await register_and_login(
        client,
        db_session,
        USER_2_DATA,
    )
    await set_user_role(db_session, UUID(admin_id), UserRole.ADMIN)
    await set_user_role(db_session, UUID(moderator_id), UserRole.MODERATOR)

    video_id = await create_video_id(client, owner_headers, caption="Analytics video")
    await set_video_status(db_session, video_id, VideoStatus.PUBLISHED)
    video = await db_session.get(Video, video_id)
    now = datetime.now(timezone.utc)
    video.published_at = now
    video.video_duration_ms = 10_000
    label = Label(name="Analytics", slug="analytics")
    db_session.add(label)
    await db_session.flush()
    db_session.add_all(
        [
            VideoLabel(video_id=video_id, label_id=label.id),
            UserFollow(follower_id=UUID(viewer_id), following_id=UUID(owner_id)),
            AIModeration(
                video_id=video_id,
                category=AIModerationCategory.NSFW,
                status=AIModerationStatus.REVIEW,
                max_score=Decimal("0.5"),
                review_threshold=Decimal("0.3"),
                block_threshold=Decimal("0.8"),
                model_version="analytics-test",
                created_at=now,
            ),
            AIModeration(
                video_id=video_id,
                category=AIModerationCategory.VIOLENCE,
                status=AIModerationStatus.ALLOW,
                max_score=Decimal("0.1"),
                review_threshold=Decimal("0.3"),
                block_threshold=Decimal("0.8"),
                model_version="analytics-allow",
                created_at=now,
            ),
            AIModeration(
                video_id=video_id,
                category=AIModerationCategory.AUDIO,
                status=AIModerationStatus.BLOCK,
                max_score=Decimal("0.9"),
                review_threshold=Decimal("0.3"),
                block_threshold=Decimal("0.8"),
                model_version="analytics-block",
                created_at=now,
            ),
            AIModeration(
                video_id=video_id,
                category=AIModerationCategory.OCR,
                status=AIModerationStatus.FAILED,
                max_score=None,
                review_threshold=Decimal("0.3"),
                block_threshold=Decimal("0.8"),
                model_version="analytics-failed",
                created_at=now,
            ),
            ModerationReview(
                video_id=video_id,
                moderator_id=UUID(moderator_id),
                status=ModerationStatus.APPROVE,
                created_at=now,
            ),
            ModerationReview(
                video_id=video_id,
                moderator_id=UUID(moderator_id),
                status=ModerationStatus.REJECT,
                created_at=now,
            ),
            VideoTrackingLog(
                event_id=uuid4(),
                user_id=UUID(viewer_id),
                video_id=video_id,
                action_type=VideoTrackingActionType.VIEW,
                watch_time=5_000,
                replay_count=0,
                created_at=now,
            ),
        ]
    )
    await db_session.commit()

    response = await client.get(
        f"{ADMIN_PREFIX}/analytics",
        params={"period": "day"},
        headers=admin_headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["series"]) == 30
    assert body["totals"]["videos_created"] == 1
    assert body["totals"]["videos_published"] == 1
    assert body["totals"]["active_viewers"] == 1
    assert body["totals"]["views"] == 1
    assert body["totals"]["qualified_views"] == 1
    assert body["totals"]["ai_allow"] == 1
    assert body["totals"]["ai_review"] == 1
    assert body["totals"]["ai_block"] == 1
    assert body["totals"]["ai_failed"] == 1
    assert body["totals"]["moderator_approved"] == 1
    assert body["totals"]["moderator_rejected"] == 1
    assert body["average_videos_per_active_user"] == 1
    assert body["top_videos"][0]["id"] == str(video_id)
    assert body["top_labels"][0]["name"] == label.name
    assert body["top_labels"][0]["score"] == 1
    assert body["top_users_by_interactions"][0]["id"] == viewer_id
    assert body["top_users_by_followers"][0]["id"] == owner_id
    assert body["system_health"]["published_videos_without_embeddings"] == 1
    assert body["system_health"]["embedding_coverage_percent"] == 0
    assert await db_session.get(User, UUID(viewer_id)) is not None

    for period, expected_points in (
        ("week", 12),
        ("month", 12),
        ("year", 5),
    ):
        period_response = await client.get(
            f"{ADMIN_PREFIX}/analytics",
            params={"period": period},
            headers=admin_headers,
        )
        assert period_response.status_code == 200
        assert len(period_response.json()["series"]) == expected_points

    invalid_period = await client.get(
        f"{ADMIN_PREFIX}/analytics",
        params={"period": "decade"},
        headers=admin_headers,
    )
    assert invalid_period.status_code == 422


@pytest.mark.asyncio
async def test_admin_dashboard_stats(client: AsyncClient, db_session: AsyncSession):
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_DATA)
    user1_headers, user1_id = await register_and_login(client, db_session, USER_1_DATA)
    user2_headers, user2_id = await register_and_login(client, db_session, USER_2_DATA)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)

    # Tạo 4 video: 1 PUBLISHED, 1 PENDING_REVIEW, 1 REJECTED, 1 đã xóa
    pub_id = await create_video_id(client, user1_headers, caption="Published")
    pending_id = await create_video_id(client, user1_headers, caption="Pending")
    rej_id = await create_video_id(client, user1_headers, caption="Rejected")
    del_id = await create_video_id(client, user1_headers, caption="Deleted")

    await set_video_status(db_session, pub_id, VideoStatus.PUBLISHED)
    await set_video_status(db_session, pending_id, VideoStatus.PENDING_REVIEW)
    await set_video_status(db_session, rej_id, VideoStatus.REJECTED)
    del_video = await db_session.get(Video, del_id)
    del_video.deleted_at = datetime.now(timezone.utc)
    await db_session.commit()

    # Tạo 1 video report OPEN, 1 comment report OPEN, 1 appeal OPEN
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{pub_id}/reports",
            json={"violation_type": VideoViolationType.COPYRIGHT_INFRINGEMENT.value},
            headers=user2_headers,
        )
    ).status_code == 201

    comment_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{pub_id}/comments",
            json={"content": "Binh luan vi pham"},
            headers=user1_headers,
        )
    ).json()["id"]
    assert (
        await client.post(
            f"{COMMENT_PREFIX}/{comment_id}/reports",
            json={"violation_type": VideoViolationType.HARASSMENT_OR_DEFAMATION.value},
            headers=user2_headers,
        )
    ).status_code == 201

    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{rej_id}/appeals",
            json={"detail": "Khieu nai video"},
            headers=user1_headers,
        )
    ).status_code == 201

    # Moderator thực hiện 3 hành động: claim -> approve video, và gửi 1 cảnh báo
    assert (
        await client.post(f"{MOD_VIDEO_PREFIX}/{pending_id}/claim", headers=mod_headers)
    ).status_code == 200
    assert (
        await client.post(
            f"{MOD_VIDEO_PREFIX}/{pending_id}/moderation-reviews",
            json={"status": ModerationStatus.APPROVE.value},
            headers=mod_headers,
        )
    ).status_code == 201
    assert (
        await client.post(
            f"{MOD_USER_PREFIX}/{user1_id}/warnings",
            json={"reason": "Canh bao lan 1"},
            headers=mod_headers,
        )
    ).status_code == 201

    # Tắt active của user2 để kiểm tra active_users < total_users
    user2 = await db_session.get(User, UUID(user2_id))
    user2.is_active = False
    await db_session.commit()

    res = await client.get(f"{ADMIN_PREFIX}/dashboard/stats", headers=admin_headers)
    assert res.status_code == 200
    body = res.json()

    assert body["total_users"] == 4
    assert body["active_users"] == 3
    assert body["total_videos"] == 3  # Không tính video đã soft-delete
    assert body["published_videos"] == 2  # 1 ban đầu + 1 vừa được APPROVE
    assert body["pending_review_videos"] == 0
    assert body["open_video_reports"] == 1
    assert body["open_comment_reports"] == 1
    assert body["open_appeals"] == 1

    # Kiểm tra thống kê hiệu suất moderator
    assert len(body["moderators"]) == 1
    mod_stats = body["moderators"][0]
    assert mod_stats["moderator_id"] == mod_id
    assert mod_stats["moderator_username"] == MOD_DATA["username"]
    assert mod_stats["claimed_videos"] == 1
    assert mod_stats["approved_videos"] == 1
    assert mod_stats["warnings_sent"] == 1
    assert mod_stats["total_actions"] == 3


@pytest.mark.asyncio
async def test_admin_audit_logs_filters_and_pagination(
    client: AsyncClient, db_session: AsyncSession
):
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_DATA)
    _, user1_id = await register_and_login(client, db_session, USER_1_DATA)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)

    # Admin tạo 1 label -> LABEL_CREATED
    label_res = await client.post(
        f"{ADMIN_PREFIX}/labels",
        json={"name": "Tech", "slug": "tech", "description": "Cong nghe"},
        headers=admin_headers,
    )
    assert label_res.status_code == 201
    label_id = label_res.json()["id"]

    # Admin cập nhật user1 -> USER_UPDATED
    assert (
        await client.patch(
            f"{ADMIN_PREFIX}/users/{user1_id}",
            json={"is_active": False},
            headers=admin_headers,
        )
    ).status_code == 200

    # Moderator cảnh báo user1 -> USER_WARNED
    assert (
        await client.post(
            f"{MOD_USER_PREFIX}/{user1_id}/warnings",
            json={"reason": "Vi pham quy dinh"},
            headers=mod_headers,
        )
    ).status_code == 201

    # Lấy toàn bộ audit logs (3 bản ghi)
    res_all = await client.get(f"{ADMIN_PREFIX}/audit-logs", headers=admin_headers)
    assert res_all.status_code == 200
    assert res_all.json()["total"] == 3

    # Filter theo actor_id & actor_role
    res_mod = await client.get(
        f"{ADMIN_PREFIX}/audit-logs",
        params={"actor_id": mod_id, "actor_role": UserRole.MODERATOR.value},
        headers=admin_headers,
    )
    assert res_mod.status_code == 200
    assert res_mod.json()["total"] == 1
    assert res_mod.json()["items"][0]["action"] == AuditAction.USER_WARNED.value

    # Filter theo action, target_type, target_id
    res_label = await client.get(
        f"{ADMIN_PREFIX}/audit-logs",
        params={
            "action": AuditAction.LABEL_CREATED.value,
            "target_type": AuditTargetType.LABEL.value,
            "target_id": label_id,
        },
        headers=admin_headers,
    )
    assert res_label.status_code == 200
    assert res_label.json()["total"] == 1
    item = res_label.json()["items"][0]
    assert item["actor_id"] == admin_id
    assert item["details"] == {"name": "Tech", "slug": "tech"}

    # Filter theo from_date / to_date
    now = datetime.now(timezone.utc)
    first_log_id = UUID(res_label.json()["items"][0]["id"])
    first_log = await db_session.get(AuditLog, first_log_id)
    first_log.created_at = now - timedelta(days=5)
    await db_session.commit()

    res_recent = await client.get(
        f"{ADMIN_PREFIX}/audit-logs",
        params={"from_date": (now - timedelta(days=1)).isoformat()},
        headers=admin_headers,
    )
    assert res_recent.status_code == 200
    assert res_recent.json()["total"] == 2

    res_old = await client.get(
        f"{ADMIN_PREFIX}/audit-logs",
        params={"to_date": (now - timedelta(days=2)).isoformat()},
        headers=admin_headers,
    )
    assert res_old.status_code == 200
    assert [i["id"] for i in res_old.json()["items"]] == [str(first_log_id)]

    # Naive ISO (không kèm offset) được hiểu là UTC
    naive_from = (now - timedelta(days=1)).replace(tzinfo=None).isoformat()
    res_naive = await client.get(
        f"{ADMIN_PREFIX}/audit-logs",
        params={"from_date": naive_from},
        headers=admin_headers,
    )
    assert res_naive.status_code == 200
    assert res_naive.json()["total"] == 2

    # ISO có offset +07:00 được quy đổi đúng về UTC
    vn_tz = timezone(timedelta(hours=7))
    vn_to = (now - timedelta(days=2)).astimezone(vn_tz).isoformat()
    res_vn_tz = await client.get(
        f"{ADMIN_PREFIX}/audit-logs",
        params={"to_date": vn_to},
        headers=admin_headers,
    )
    assert res_vn_tz.status_code == 200
    assert [i["id"] for i in res_vn_tz.json()["items"]] == [str(first_log_id)]

    # Phân trang & validation query params
    res_page = await client.get(
        f"{ADMIN_PREFIX}/audit-logs",
        params={"page": 1, "page_size": 2},
        headers=admin_headers,
    )
    assert res_page.status_code == 200
    assert res_page.json()["total"] == 3
    assert res_page.json()["total_pages"] == 2
    assert len(res_page.json()["items"]) == 2

    assert (
        await client.get(
            f"{ADMIN_PREFIX}/audit-logs", params={"page": 0}, headers=admin_headers
        )
    ).status_code == 422
    assert (
        await client.get(
            f"{ADMIN_PREFIX}/audit-logs",
            params={"page_size": 101},
            headers=admin_headers,
        )
    ).status_code == 422


@pytest.mark.asyncio
async def test_delete_admin_video_permissions_storage_and_audit(
    client: AsyncClient, db_session: AsyncSession, fake_storage
):
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_DATA)
    user_headers, _ = await register_and_login(client, db_session, USER_1_DATA)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)

    video_id = await create_video_id(client, user_headers, caption="Admin Delete")
    raw_key = f"raw/{video_id}/source.mp4"
    hls_key = f"hls/{video_id}/master.m3u8"
    fake_storage.files.update({raw_key, hls_key})

    # Chưa đăng nhập -> 401
    assert (await client.delete(f"{ADMIN_PREFIX}/videos/{video_id}")).status_code == 401

    # USER & MODERATOR -> 403
    for headers in (user_headers, mod_headers):
        assert (
            await client.delete(f"{ADMIN_PREFIX}/videos/{video_id}", headers=headers)
        ).status_code == 403

    # Video không tồn tại -> 404
    assert (
        await client.delete(f"{ADMIN_PREFIX}/videos/{uuid4()}", headers=admin_headers)
    ).status_code == 404

    # Lỗi xóa file trên storage -> 502, không soft-delete & không tạo AuditLog
    fake_storage.fail_delete_keys = [raw_key]
    res_fail = await client.delete(
        f"{ADMIN_PREFIX}/videos/{video_id}", headers=admin_headers
    )
    assert res_fail.status_code == 502
    video = await db_session.get(Video, video_id)
    await db_session.refresh(video)
    assert video.deleted_at is None
    logs_after_fail = (
        (
            await db_session.execute(
                select(AuditLog).where(AuditLog.action == AuditAction.VIDEO_DELETED)
            )
        )
        .scalars()
        .all()
    )
    assert logs_after_fail == []

    # Admin xóa thành công -> 200, xóa storage cả raw/ lẫn hls/, ghi AuditLog
    fake_storage.fail_delete_keys = []
    res_ok = await client.delete(
        f"{ADMIN_PREFIX}/videos/{video_id}", headers=admin_headers
    )
    assert res_ok.status_code == 200
    assert set(fake_storage.deleted_keys) == {raw_key, hls_key}
    await db_session.refresh(video)
    assert video.deleted_at is not None

    logs = (
        (
            await db_session.execute(
                select(AuditLog).where(AuditLog.action == AuditAction.VIDEO_DELETED)
            )
        )
        .scalars()
        .all()
    )
    assert len(logs) == 1
    assert logs[0].actor_id == UUID(admin_id)
    assert logs[0].target_type == AuditTargetType.VIDEO
    assert logs[0].target_id == video_id

    # Xóa lại lần 2 -> 404
    assert (
        await client.delete(f"{ADMIN_PREFIX}/videos/{video_id}", headers=admin_headers)
    ).status_code == 404

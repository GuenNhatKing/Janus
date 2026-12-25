from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from helpers import (
    MOD_USER_PREFIX,
    VIDEO_PREFIX,
    create_video,
    create_video_id,
    make_user_data,
    register_and_login,
    set_user_role,
)
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import EMAIL_MODERATION_ACTION_TASK
from app.core.enums import (
    OutboxEventStatus,
    UserModerationActionType,
    UserRole,
    VideoStatus,
)
from app.models.outbox_event import OutboxEvent
from app.models.user import User
from app.models.user_moderation_action import UserModerationAction
from app.models.video import Video

TARGET_DATA = make_user_data("targetuser", "target@example.com", "Target User")
OTHER_DATA = make_user_data("otheruser", "other@example.com", "Other User")
MOD_DATA = make_user_data("moduser", "mod@example.com", "Mod User")
ADMIN_DATA = make_user_data("adminuser", "admin@example.com", "Admin User")
SUPER_ADMIN_DATA = make_user_data("superadmin", "super@example.com", "Super Admin")


@pytest.mark.asyncio
async def test_moderation_users_auth_and_permissions(
    client: AsyncClient, db_session: AsyncSession
):
    target_headers, target_id = await register_and_login(
        client, db_session, TARGET_DATA
    )
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_DATA)
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    super_headers, super_id = await register_and_login(
        client, db_session, SUPER_ADMIN_DATA
    )
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)
    await set_user_role(db_session, super_id, UserRole.SUPER_ADMIN)

    warn_payload = {"reason": "Vi pham quy dinh"}
    suspend_payload = {"reason": "Tai pham nhieu lan", "duration_days": 3}

    # Chưa đăng nhập -> 401
    assert (await client.get(f"{MOD_USER_PREFIX}/{target_id}")).status_code == 401
    assert (
        await client.post(f"{MOD_USER_PREFIX}/{target_id}/warnings", json=warn_payload)
    ).status_code == 401
    assert (
        await client.post(
            f"{MOD_USER_PREFIX}/{target_id}/suspend", json=suspend_payload
        )
    ).status_code == 401

    # USER thường bị chặn toàn bộ -> 403
    assert (
        await client.get(f"{MOD_USER_PREFIX}/{target_id}", headers=target_headers)
    ).status_code == 403
    assert (
        await client.post(
            f"{MOD_USER_PREFIX}/{target_id}/warnings",
            json=warn_payload,
            headers=target_headers,
        )
    ).status_code == 403
    assert (
        await client.post(
            f"{MOD_USER_PREFIX}/{target_id}/suspend",
            json=suspend_payload,
            headers=target_headers,
        )
    ).status_code == 403

    # ADMIN và SUPER_ADMIN: chỉ được xem lịch sử (GET -> 200),
    # không được xử phạt (POST -> 403)
    for headers in (admin_headers, super_headers):
        assert (
            await client.get(f"{MOD_USER_PREFIX}/{target_id}", headers=headers)
        ).status_code == 200
        assert (
            await client.post(
                f"{MOD_USER_PREFIX}/{target_id}/warnings",
                json=warn_payload,
                headers=headers,
            )
        ).status_code == 403
        assert (
            await client.post(
                f"{MOD_USER_PREFIX}/{target_id}/suspend",
                json=suspend_payload,
                headers=headers,
            )
        ).status_code == 403

    # Target không tồn tại -> 404
    assert (
        await client.get(f"{MOD_USER_PREFIX}/{uuid4()}", headers=mod_headers)
    ).status_code == 404

    # Không thể xem/xử phạt tài khoản không phải USER (VD: ADMIN) -> 403
    assert (
        await client.get(f"{MOD_USER_PREFIX}/{admin_id}", headers=mod_headers)
    ).status_code == 403
    assert (
        await client.post(
            f"{MOD_USER_PREFIX}/{admin_id}/warnings",
            json=warn_payload,
            headers=mod_headers,
        )
    ).status_code == 403
    assert (
        await client.post(
            f"{MOD_USER_PREFIX}/{admin_id}/suspend",
            json=suspend_payload,
            headers=mod_headers,
        )
    ).status_code == 403

    # Target đã bị soft-delete -> 404
    target_user = await db_session.get(User, UUID(target_id))
    target_user.deleted_at = datetime.now(timezone.utc)
    await db_session.commit()
    assert (
        await client.get(f"{MOD_USER_PREFIX}/{target_id}", headers=mod_headers)
    ).status_code == 404


@pytest.mark.asyncio
async def test_create_user_warning_context_and_outbox(
    client: AsyncClient, db_session: AsyncSession
):
    target_headers, target_id = await register_and_login(
        client, db_session, TARGET_DATA
    )
    other_headers, _ = await register_and_login(client, db_session, OTHER_DATA)
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_DATA)
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)

    target_video_id = await create_video_id(
        client, target_headers, caption="Target Vid"
    )
    other_video_id = await create_video_id(client, other_headers, caption="Other Vid")

    other_video = await db_session.get(Video, other_video_id)
    other_video.status = VideoStatus.PUBLISHED
    other_video.published_at = datetime.now(timezone.utc)
    await db_session.commit()

    target_comment_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{other_video_id}/comments",
            json={"content": "Binh luan cua target"},
            headers=target_headers,
        )
    ).json()["id"]
    other_comment_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{other_video_id}/comments",
            json={"content": "Binh luan cua other"},
            headers=other_headers,
        )
    ).json()["id"]

    # Lỗi context: truyền cả video_id và comment_id -> 422
    assert (
        await client.post(
            f"{MOD_USER_PREFIX}/{target_id}/warnings",
            json={
                "reason": "Vi pham",
                "video_id": str(target_video_id),
                "comment_id": target_comment_id,
            },
            headers=mod_headers,
        )
    ).status_code == 422

    # Lỗi context: video hoặc comment không thuộc target -> 422
    assert (
        await client.post(
            f"{MOD_USER_PREFIX}/{target_id}/warnings",
            json={"reason": "Vi pham", "video_id": str(other_video_id)},
            headers=mod_headers,
        )
    ).status_code == 422
    assert (
        await client.post(
            f"{MOD_USER_PREFIX}/{target_id}/warnings",
            json={"reason": "Vi pham", "comment_id": other_comment_id},
            headers=mod_headers,
        )
    ).status_code == 422

    # Lỗi validation payload: reason rỗng hoặc field thừa -> 422
    assert (
        await client.post(
            f"{MOD_USER_PREFIX}/{target_id}/warnings",
            json={"reason": "   "},
            headers=mod_headers,
        )
    ).status_code == 422
    assert (
        await client.post(
            f"{MOD_USER_PREFIX}/{target_id}/warnings",
            json={"reason": "Vi pham", "extra": True},
            headers=mod_headers,
        )
    ).status_code == 422

    # Tạo cảnh báo hợp lệ gắn với video của target -> 201 & tạo OutboxEvent
    res_warn = await client.post(
        f"{MOD_USER_PREFIX}/{target_id}/warnings",
        json={
            "reason": "  Noi dung khong phu hop  ",
            "video_id": str(target_video_id),
        },
        headers=mod_headers,
    )
    assert res_warn.status_code == 201
    body = res_warn.json()
    assert body["user_id"] == target_id
    assert body["moderator_id"] == mod_id
    assert body["action_type"] == UserModerationActionType.WARNING.value
    assert body["reason"] == "Noi dung khong phu hop"
    assert body["video_id"] == str(target_video_id)
    assert body["comment_id"] is None
    assert body["expires_at"] is None

    # Tạo cảnh báo hợp lệ gắn với comment của target -> 201
    res_warn_cmt = await client.post(
        f"{MOD_USER_PREFIX}/{target_id}/warnings",
        json={
            "reason": "Binh luan vi pham",
            "comment_id": target_comment_id,
        },
        headers=mod_headers,
    )
    assert res_warn_cmt.status_code == 201
    assert res_warn_cmt.json()["comment_id"] == target_comment_id
    assert res_warn_cmt.json()["video_id"] is None

    events = (
        (
            await db_session.execute(
                select(OutboxEvent).where(
                    OutboxEvent.task_name == EMAIL_MODERATION_ACTION_TASK
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(events) == 2
    assert events[0].status == OutboxEventStatus.PENDING
    assert events[0].payload["recipient"] == TARGET_DATA["email"]
    assert events[0].payload["action_type"] == UserModerationActionType.WARNING.value
    assert events[0].payload["expires_at"] is None


@pytest.mark.asyncio
async def test_suspend_user_stacking_and_posting_block(
    client: AsyncClient, db_session: AsyncSession
):
    target_headers, target_id = await register_and_login(
        client, db_session, TARGET_DATA
    )
    other_headers, _ = await register_and_login(client, db_session, OTHER_DATA)
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_DATA)
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)

    pub_video_id = await create_video_id(client, other_headers, caption="Public Video")
    pub_video = await db_session.get(Video, pub_video_id)
    pub_video.status = VideoStatus.PUBLISHED
    pub_video.published_at = datetime.now(timezone.utc)
    await db_session.commit()

    # duration_days không thuộc Literal[3, 7, 14, 30] -> 422
    assert (
        await client.post(
            f"{MOD_USER_PREFIX}/{target_id}/suspend",
            json={"reason": "Spam lien tuc", "duration_days": 2},
            headers=mod_headers,
        )
    ).status_code == 422

    # Đình chỉ 3 ngày -> 201
    res_1 = await client.post(
        f"{MOD_USER_PREFIX}/{target_id}/suspend",
        json={"reason": "Spam lien tuc", "duration_days": 3},
        headers=mod_headers,
    )
    assert res_1.status_code == 201
    body_1 = res_1.json()
    assert body_1["action_type"] == UserModerationActionType.SUSPENSION.value
    exp_1 = datetime.fromisoformat(body_1["expires_at"])

    # Khi đang bị đình chỉ: không được đăng video và không được bình luận -> 403
    expected_exp_text = exp_1.astimezone(timezone.utc).strftime("%d/%m/%Y %H:%M UTC")
    blocked_video_res = await create_video(client, target_headers)
    assert blocked_video_res.status_code == 403
    assert expected_exp_text in blocked_video_res.json()["detail"]
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{pub_video_id}/comments",
            json={"content": "Thu binh luan"},
            headers=target_headers,
        )
    ).status_code == 403

    # Đình chỉ thêm 7 ngày -> cộng dồn từ mốc exp_1 (+7 ngày)
    res_2 = await client.post(
        f"{MOD_USER_PREFIX}/{target_id}/suspend",
        json={"reason": "Tiep tuc vi pham", "duration_days": 7},
        headers=mod_headers,
    )
    assert res_2.status_code == 201
    exp_2 = datetime.fromisoformat(res_2.json()["expires_at"])
    assert abs((exp_2 - exp_1) - timedelta(days=7)) < timedelta(seconds=5)

    # Kiểm tra đã tạo 2 OutboxEvent cho 2 lần đình chỉ
    events = (
        (
            await db_session.execute(
                select(OutboxEvent).where(
                    OutboxEvent.task_name == EMAIL_MODERATION_ACTION_TASK
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(events) == 2
    assert all(
        e.payload["action_type"] == UserModerationActionType.SUSPENSION.value
        and e.payload["expires_at"] is not None
        for e in events
    )

    # Hết thời gian đình chỉ -> user được phép đăng video và bình luận trở lại -> 201
    actions = (
        (
            await db_session.execute(
                select(UserModerationAction).where(
                    UserModerationAction.user_id == UUID(target_id)
                )
            )
        )
        .scalars()
        .all()
    )
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    for action in actions:
        action.expires_at = past
    await db_session.commit()

    assert (await create_video(client, target_headers)).status_code == 201
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{pub_video_id}/comments",
            json={"content": "Binh luan sau khi het dinh chi"},
            headers=target_headers,
        )
    ).status_code == 201


@pytest.mark.asyncio
async def test_get_user_moderation_history_pagination(
    client: AsyncClient, db_session: AsyncSession
):
    _, target_id = await register_and_login(client, db_session, TARGET_DATA)
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_DATA)
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)

    assert (
        await client.post(
            f"{MOD_USER_PREFIX}/{target_id}/warnings",
            json={"reason": "Canh bao 1"},
            headers=mod_headers,
        )
    ).status_code == 201
    assert (
        await client.post(
            f"{MOD_USER_PREFIX}/{target_id}/suspend",
            json={"reason": "Dinh chi 1", "duration_days": 3},
            headers=mod_headers,
        )
    ).status_code == 201

    res = await client.get(
        f"{MOD_USER_PREFIX}/{target_id}",
        params={"page": 1, "page_size": 1},
        headers=mod_headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["user"]["id"] == target_id
    assert body["total"] == 2
    assert body["page"] == 1
    assert body["page_size"] == 1
    assert body["total_pages"] == 2
    assert len(body["items"]) == 1

    # Validation query params -> 422
    assert (
        await client.get(
            f"{MOD_USER_PREFIX}/{target_id}",
            params={"page": 0},
            headers=mod_headers,
        )
    ).status_code == 422
    assert (
        await client.get(
            f"{MOD_USER_PREFIX}/{target_id}",
            params={"page_size": 101},
            headers=mod_headers,
        )
    ).status_code == 422

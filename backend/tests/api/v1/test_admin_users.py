from uuid import UUID, uuid4

import pytest
from helpers import (
    ADMIN_PREFIX,
    USER_PREFIX,
    create_video_id,
    make_user_data,
    register_and_login,
    set_user_role,
)
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    ReportStatus,
    UserModerationActionType,
    UserRole,
    VideoStatus,
    VideoViolationType,
)
from app.models.user import User
from app.models.user_follow import UserFollow
from app.models.user_moderation_action import UserModerationAction
from app.models.video import Video
from app.models.video_appeal import VideoAppeal
from app.models.video_bookmark import VideoBookmark
from app.models.video_comment import VideoComment
from app.models.video_comment_report import VideoCommentReport
from app.models.video_like import VideoLike
from app.models.video_report import VideoReport

SUPER_ADMIN_DATA = make_user_data("superadmin", "super@example.com", "Super Admin")
ADMIN_1_DATA = make_user_data("adminone", "admin1@example.com", "Admin One")
ADMIN_2_DATA = make_user_data("admintwo", "admin2@example.com", "Admin Two")
MOD_DATA = make_user_data("moduser", "mod@example.com", "Mod User")
NORMAL_USER_DATA = make_user_data("normaluser", "normal@example.com", "Normal User")


@pytest.mark.asyncio
async def test_admin_users_auth_and_permissions(
    client: AsyncClient, db_session: AsyncSession
):
    user_headers, user_id = await register_and_login(
        client, db_session, NORMAL_USER_DATA
    )
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_DATA)
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)

    # Chưa đăng nhập -> 401
    assert (await client.get(f"{ADMIN_PREFIX}/users")).status_code == 401
    assert (await client.get(f"{ADMIN_PREFIX}/users/{user_id}")).status_code == 401
    assert (
        await client.patch(f"{ADMIN_PREFIX}/users/{user_id}", json={"is_active": False})
    ).status_code == 401
    assert (await client.delete(f"{ADMIN_PREFIX}/users/{user_id}")).status_code == 401

    # USER và MODERATOR không có quyền admin -> 403
    for headers in (user_headers, mod_headers):
        assert (
            await client.get(f"{ADMIN_PREFIX}/users", headers=headers)
        ).status_code == 403
        assert (
            await client.get(f"{ADMIN_PREFIX}/users/{user_id}", headers=headers)
        ).status_code == 403
        assert (
            await client.patch(
                f"{ADMIN_PREFIX}/users/{user_id}",
                json={"is_active": False},
                headers=headers,
            )
        ).status_code == 403
        assert (
            await client.delete(f"{ADMIN_PREFIX}/users/{user_id}", headers=headers)
        ).status_code == 403


@pytest.mark.asyncio
async def test_list_admin_users_search_filter_and_pagination(
    client: AsyncClient, db_session: AsyncSession
):
    super_headers, super_id = await register_and_login(
        client, db_session, SUPER_ADMIN_DATA
    )
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_1_DATA)
    _, mod_id = await register_and_login(client, db_session, MOD_DATA)
    _, user_id = await register_and_login(client, db_session, NORMAL_USER_DATA)

    await set_user_role(db_session, super_id, UserRole.SUPER_ADMIN)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)

    # Đánh dấu normal user inactive để test filter is_active
    normal_user = await db_session.get(User, UUID(user_id))
    normal_user.is_active = False
    await db_session.commit()

    # SUPER_ADMIN thấy cả 4 tài khoản (bao gồm SUPER_ADMIN)
    res_super = await client.get(f"{ADMIN_PREFIX}/users", headers=super_headers)
    assert res_super.status_code == 200
    assert res_super.json()["total"] == 4

    # ADMIN không thấy SUPER_ADMIN (chỉ còn 3)
    res_admin = await client.get(f"{ADMIN_PREFIX}/users", headers=admin_headers)
    assert res_admin.status_code == 200
    admin_body = res_admin.json()
    assert admin_body["total"] == 3
    assert super_id not in [u["id"] for u in admin_body["items"]]

    # Filter theo role và is_active
    res_mod = await client.get(
        f"{ADMIN_PREFIX}/users",
        params={"role": UserRole.MODERATOR.value},
        headers=admin_headers,
    )
    assert res_mod.status_code == 200
    assert [u["id"] for u in res_mod.json()["items"]] == [mod_id]

    res_inactive = await client.get(
        f"{ADMIN_PREFIX}/users",
        params={"is_active": False},
        headers=admin_headers,
    )
    assert res_inactive.status_code == 200
    assert [u["id"] for u in res_inactive.json()["items"]] == [user_id]

    # Search theo email, username, display_name (case-insensitive)
    res_email = await client.get(
        f"{ADMIN_PREFIX}/users",
        params={"search": "NORMAL@EXAMPLE.COM"},
        headers=admin_headers,
    )
    assert res_email.status_code == 200
    assert [u["id"] for u in res_email.json()["items"]] == [user_id]

    res_name = await client.get(
        f"{ADMIN_PREFIX}/users",
        params={"search": "mod user"},
        headers=admin_headers,
    )
    assert res_name.status_code == 200
    assert [u["id"] for u in res_name.json()["items"]] == [mod_id]

    # Phân trang & validation query params
    res_page = await client.get(
        f"{ADMIN_PREFIX}/users",
        params={"page": 1, "page_size": 2},
        headers=admin_headers,
    )
    assert res_page.status_code == 200
    page_body = res_page.json()
    assert page_body["total"] == 3
    assert page_body["page"] == 1
    assert page_body["page_size"] == 2
    assert page_body["total_pages"] == 2
    assert len(page_body["items"]) == 2

    assert (
        await client.get(
            f"{ADMIN_PREFIX}/users", params={"page": 0}, headers=admin_headers
        )
    ).status_code == 422
    assert (
        await client.get(
            f"{ADMIN_PREFIX}/users", params={"page_size": 101}, headers=admin_headers
        )
    ).status_code == 422


@pytest.mark.asyncio
async def test_get_admin_user_by_id(client: AsyncClient, db_session: AsyncSession):
    super_headers, super_id = await register_and_login(
        client, db_session, SUPER_ADMIN_DATA
    )
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_1_DATA)
    _, user_id = await register_and_login(client, db_session, NORMAL_USER_DATA)

    await set_user_role(db_session, super_id, UserRole.SUPER_ADMIN)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)

    # Không tồn tại -> 404
    assert (
        await client.get(f"{ADMIN_PREFIX}/users/{uuid4()}", headers=admin_headers)
    ).status_code == 404

    # ADMIN xem user thường -> 200, có đầy đủ email, role, is_active, deleted_at
    res_user = await client.get(
        f"{ADMIN_PREFIX}/users/{user_id}", headers=admin_headers
    )
    assert res_user.status_code == 200
    body = res_user.json()
    assert body["id"] == user_id
    assert body["email"] == NORMAL_USER_DATA["email"]
    assert body["role"] == UserRole.USER.value
    assert body["is_active"] is True
    assert body["deleted_at"] is None

    # ADMIN không được xem SUPER_ADMIN -> 403
    assert (
        await client.get(f"{ADMIN_PREFIX}/users/{super_id}", headers=admin_headers)
    ).status_code == 403

    # SUPER_ADMIN xem chính mình -> 200
    assert (
        await client.get(f"{ADMIN_PREFIX}/users/{super_id}", headers=super_headers)
    ).status_code == 200


@pytest.mark.asyncio
async def test_admin_user_details_activity_and_paginated_moderation_history(
    client: AsyncClient, db_session: AsyncSession
):
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_1_DATA)
    target_headers, target_id = await register_and_login(
        client, db_session, NORMAL_USER_DATA
    )
    other_headers, other_id = await register_and_login(client, db_session, MOD_DATA)
    _, super_id = await register_and_login(client, db_session, SUPER_ADMIN_DATA)

    await set_user_role(db_session, admin_id, UserRole.ADMIN)
    await set_user_role(db_session, other_id, UserRole.MODERATOR)
    await set_user_role(db_session, super_id, UserRole.SUPER_ADMIN)

    target_video_id = await create_video_id(client, target_headers)
    other_video_id = await create_video_id(client, other_headers)
    target_video = await db_session.get(Video, target_video_id)
    target_video.status = VideoStatus.PUBLISHED
    target_video.view_count = 73
    await db_session.commit()

    received_comment = VideoComment(
        video_id=target_video_id,
        author_id=UUID(other_id),
        content="Comment on target video",
    )
    written_comment = VideoComment(
        video_id=other_video_id,
        author_id=UUID(target_id),
        content="Comment by target",
    )
    db_session.add_all([received_comment, written_comment])
    await db_session.flush()
    db_session.add_all(
        [
            VideoLike(video_id=target_video_id, user_id=UUID(other_id)),
            VideoLike(video_id=other_video_id, user_id=UUID(target_id)),
            VideoBookmark(user_id=UUID(target_id), video_id=other_video_id),
            UserFollow(follower_id=UUID(other_id), following_id=UUID(target_id)),
            UserFollow(follower_id=UUID(target_id), following_id=UUID(other_id)),
            VideoReport(video_id=other_video_id, reporter_id=UUID(target_id)),
            VideoReport(video_id=target_video_id, reporter_id=UUID(other_id)),
            VideoCommentReport(
                comment_id=written_comment.id,
                reporter_id=UUID(other_id),
                violation_type=VideoViolationType.HARASSMENT_OR_DEFAMATION,
                status=ReportStatus.OPEN,
            ),
            VideoCommentReport(
                comment_id=received_comment.id,
                reporter_id=UUID(target_id),
                violation_type=VideoViolationType.HARASSMENT_OR_DEFAMATION,
                status=ReportStatus.OPEN,
            ),
            VideoAppeal(
                video_id=target_video_id,
                appellant_id=UUID(target_id),
                detail="Appeal detail",
            ),
            UserModerationAction(
                user_id=UUID(target_id),
                moderator_id=UUID(admin_id),
                action_type=UserModerationActionType.WARNING,
                reason="First warning",
            ),
            UserModerationAction(
                user_id=UUID(target_id),
                moderator_id=UUID(admin_id),
                action_type=UserModerationActionType.SUSPENSION,
                reason="Temporary suspension",
            ),
        ]
    )
    await db_session.commit()

    url = f"{ADMIN_PREFIX}/users/{target_id}/details"
    assert (await client.get(url)).status_code == 401
    assert (await client.get(url, headers=target_headers)).status_code == 403
    assert (
        await client.get(
            f"{ADMIN_PREFIX}/users/{super_id}/details",
            headers=admin_headers,
        )
    ).status_code == 403

    response = await client.get(
        url,
        params={"page": 1, "page_size": 1},
        headers=admin_headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["id"] == target_id
    assert body["user"]["is_email_verified"] is True
    assert "password_hash" not in body["user"]
    assert "token_version" not in body["user"]
    assert body["activity"]["videos_by_status"][VideoStatus.PUBLISHED.value] == 1
    assert body["activity"]["video_views"] == 73
    assert body["activity"]["video_likes_received"] == 1
    assert body["activity"]["video_comments_received"] == 1
    assert body["activity"]["comments_written"] == 1
    assert body["activity"]["video_likes_given"] == 1
    assert body["activity"]["bookmarks"] == 1
    assert body["activity"]["followers"] == 1
    assert body["activity"]["following"] == 1
    assert body["activity"]["reports_submitted"] == 2
    assert body["activity"]["video_reports_received"] == 1
    assert body["activity"]["comment_reports_received"] == 1
    assert body["activity"]["appeals_submitted"] == 1
    assert body["activity"]["moderation_actions"] == 2
    assert body["moderation_actions_total"] == 2
    assert body["total_pages"] == 2
    assert body["moderation_actions"][0]["moderator_username"] == "adminone"

    second_page = await client.get(
        url,
        params={"page": 2, "page_size": 1},
        headers=admin_headers,
    )
    assert second_page.status_code == 200
    second_page_action_id = second_page.json()["moderation_actions"][0]["id"]
    first_page_action_id = body["moderation_actions"][0]["id"]
    assert second_page_action_id != first_page_action_id

    assert (
        await client.get(
            url,
            params={"page": 0},
            headers=admin_headers,
        )
    ).status_code == 422


@pytest.mark.asyncio
async def test_update_admin_user_role_and_status(
    client: AsyncClient, db_session: AsyncSession
):
    super_headers, super_id = await register_and_login(
        client, db_session, SUPER_ADMIN_DATA
    )
    admin_1_headers, admin_1_id = await register_and_login(
        client, db_session, ADMIN_1_DATA
    )
    _, admin_2_id = await register_and_login(client, db_session, ADMIN_2_DATA)
    _, user_id = await register_and_login(client, db_session, NORMAL_USER_DATA)

    await set_user_role(db_session, super_id, UserRole.SUPER_ADMIN)
    await set_user_role(db_session, admin_1_id, UserRole.ADMIN)
    await set_user_role(db_session, admin_2_id, UserRole.ADMIN)

    # Không tồn tại -> 404
    assert (
        await client.patch(
            f"{ADMIN_PREFIX}/users/{uuid4()}",
            json={"role": UserRole.MODERATOR.value},
            headers=admin_1_headers,
        )
    ).status_code == 404

    # Validation lỗi: không cho gán SUPER_ADMIN hoặc truyền field thừa -> 422
    assert (
        await client.patch(
            f"{ADMIN_PREFIX}/users/{user_id}",
            json={"role": UserRole.SUPER_ADMIN.value},
            headers=super_headers,
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"{ADMIN_PREFIX}/users/{user_id}",
            json={"email": "hack@example.com"},
            headers=admin_1_headers,
        )
    ).status_code == 422

    # ADMIN cập nhật user thường (role -> MODERATOR, is_active -> False) -> 200
    res_ok = await client.patch(
        f"{ADMIN_PREFIX}/users/{user_id}",
        json={"role": UserRole.MODERATOR.value, "is_active": False},
        headers=admin_1_headers,
    )
    assert res_ok.status_code == 200
    body = res_ok.json()
    assert body["role"] == UserRole.MODERATOR.value
    assert body["is_active"] is False

    # ADMIN không được sửa ADMIN khác hoặc SUPER_ADMIN -> 403
    assert (
        await client.patch(
            f"{ADMIN_PREFIX}/users/{admin_2_id}",
            json={"is_active": False},
            headers=admin_1_headers,
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"{ADMIN_PREFIX}/users/{super_id}",
            json={"is_active": False},
            headers=admin_1_headers,
        )
    ).status_code == 403

    # SUPER_ADMIN được sửa ADMIN khác -> 200
    res_demote = await client.patch(
        f"{ADMIN_PREFIX}/users/{admin_2_id}",
        json={"role": UserRole.USER.value},
        headers=super_headers,
    )
    assert res_demote.status_code == 200
    assert res_demote.json()["role"] == UserRole.USER.value

    # SUPER_ADMIN không thể tự hạ quyền hoặc tự khóa tài khoản của chính mình -> 403
    assert (
        await client.patch(
            f"{ADMIN_PREFIX}/users/{super_id}",
            json={"role": UserRole.ADMIN.value},
            headers=super_headers,
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"{ADMIN_PREFIX}/users/{super_id}",
            json={"is_active": False},
            headers=super_headers,
        )
    ).status_code == 403


@pytest.mark.asyncio
async def test_delete_admin_user_soft_delete_and_revoke_tokens(
    client: AsyncClient, db_session: AsyncSession
):
    super_headers, super_id = await register_and_login(
        client, db_session, SUPER_ADMIN_DATA
    )
    admin_1_headers, admin_1_id = await register_and_login(
        client, db_session, ADMIN_1_DATA
    )
    _, admin_2_id = await register_and_login(client, db_session, ADMIN_2_DATA)
    user_headers, user_id = await register_and_login(
        client, db_session, NORMAL_USER_DATA
    )

    await set_user_role(db_session, super_id, UserRole.SUPER_ADMIN)
    await set_user_role(db_session, admin_1_id, UserRole.ADMIN)
    await set_user_role(db_session, admin_2_id, UserRole.ADMIN)

    # Không tồn tại -> 404
    assert (
        await client.delete(f"{ADMIN_PREFIX}/users/{uuid4()}", headers=admin_1_headers)
    ).status_code == 404

    # Không ai được xóa SUPER_ADMIN (kể cả chính SUPER_ADMIN) -> 403
    assert (
        await client.delete(f"{ADMIN_PREFIX}/users/{super_id}", headers=admin_1_headers)
    ).status_code == 403
    assert (
        await client.delete(f"{ADMIN_PREFIX}/users/{super_id}", headers=super_headers)
    ).status_code == 403

    # ADMIN không được xóa ADMIN khác -> 403
    assert (
        await client.delete(
            f"{ADMIN_PREFIX}/users/{admin_2_id}", headers=admin_1_headers
        )
    ).status_code == 403

    # ADMIN xóa mềm user thường -> 204
    res_del = await client.delete(
        f"{ADMIN_PREFIX}/users/{user_id}", headers=admin_1_headers
    )
    assert res_del.status_code == 204

    user_db = await db_session.get(User, UUID(user_id))
    await db_session.refresh(user_db)
    assert user_db.deleted_at is not None
    assert user_db.is_active is False

    # Token cũ của user bị xóa không còn dùng được -> 401
    assert (
        await client.get(f"{USER_PREFIX}/me", headers=user_headers)
    ).status_code == 401

    # Xóa lại lần nữa -> 404
    assert (
        await client.delete(f"{ADMIN_PREFIX}/users/{user_id}", headers=admin_1_headers)
    ).status_code == 404

    # SUPER_ADMIN được xóa ADMIN khác -> 204
    assert (
        await client.delete(f"{ADMIN_PREFIX}/users/{admin_2_id}", headers=super_headers)
    ).status_code == 204

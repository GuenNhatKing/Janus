from uuid import UUID, uuid4

import pytest
from helpers import (
    COMMENT_PREFIX,
    MOD_COMMENT_PREFIX,
    VIDEO_PREFIX,
    create_video_id,
    make_user_data,
    publish_video,
    register_and_login,
    set_user_role,
)
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    ReportStatus,
    UserRole,
    VideoViolationType,
    VideoVisibility,
)
from app.models.video_comment import VideoComment
from app.models.video_comment_report import VideoCommentReport

OWNER_DATA = make_user_data("owneruser", "owner@example.com", "Owner User")
AUTHOR_DATA = make_user_data("authoruser", "author@example.com", "Author User")
REPORTER_DATA = make_user_data("reporter", "reporter@example.com", "Reporter User")
MOD_DATA = make_user_data("moduser", "mod@example.com", "Mod User")
ADMIN_DATA = make_user_data("adminuser", "admin@example.com", "Admin User")
SUPER_ADMIN_DATA = make_user_data("superadmin", "super@example.com", "Super Admin")


@pytest.mark.asyncio
async def test_create_comment_report(client: AsyncClient, db_session: AsyncSession):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    author_headers, _ = await register_and_login(client, db_session, AUTHOR_DATA)
    reporter_headers, _ = await register_and_login(client, db_session, REPORTER_DATA)

    video_id = await create_video_id(client, owner_headers)
    video = await publish_video(db_session, video_id)

    comment_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments",
            json={"content": "Binh luan vi pham"},
            headers=author_headers,
        )
    ).json()["id"]

    payload = {
        "violation_type": VideoViolationType.HARASSMENT_OR_DEFAMATION.value,
        "detail": "  Ngon tu cong kich  ",
    }

    # Chưa đăng nhập -> 401
    assert (
        await client.post(f"{COMMENT_PREFIX}/{comment_id}/reports", json=payload)
    ).status_code == 401

    # Comment không tồn tại -> 404
    assert (
        await client.post(
            f"{COMMENT_PREFIX}/{uuid4()}/reports",
            json=payload,
            headers=reporter_headers,
        )
    ).status_code == 404

    # Tự báo cáo bình luận của chính mình -> 403
    assert (
        await client.post(
            f"{COMMENT_PREFIX}/{comment_id}/reports",
            json=payload,
            headers=author_headers,
        )
    ).status_code == 403

    # Validation lỗi: detail chỉ có khoảng trắng hoặc field thừa -> 422
    assert (
        await client.post(
            f"{COMMENT_PREFIX}/{comment_id}/reports",
            json={**payload, "detail": "   "},
            headers=reporter_headers,
        )
    ).status_code == 422
    assert (
        await client.post(
            f"{COMMENT_PREFIX}/{comment_id}/reports",
            json={**payload, "extra": True},
            headers=reporter_headers,
        )
    ).status_code == 422

    # Báo cáo hợp lệ -> 201
    res_ok = await client.post(
        f"{COMMENT_PREFIX}/{comment_id}/reports",
        json=payload,
        headers=reporter_headers,
    )
    assert res_ok.status_code == 201
    body = res_ok.json()
    assert body["comment_id"] == comment_id
    assert body["violation_type"] == VideoViolationType.HARASSMENT_OR_DEFAMATION.value
    assert body["detail"] == "Ngon tu cong kich"
    assert body["status"] == ReportStatus.OPEN.value

    # Báo cáo lại lần 2 -> 409
    assert (
        await client.post(
            f"{COMMENT_PREFIX}/{comment_id}/reports",
            json=payload,
            headers=reporter_headers,
        )
    ).status_code == 409

    # Video chuyển sang PRIVATE -> người khác báo cáo nhận 404
    video.visibility = VideoVisibility.PRIVATE
    await db_session.commit()
    assert (
        await client.post(
            f"{COMMENT_PREFIX}/{comment_id}/reports",
            json=payload,
            headers=reporter_headers,
        )
    ).status_code == 404


@pytest.mark.asyncio
async def test_moderation_comments_auth_and_permissions(
    client: AsyncClient, db_session: AsyncSession
):
    user_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    super_headers, super_id = await register_and_login(
        client, db_session, SUPER_ADMIN_DATA
    )
    await set_user_role(db_session, admin_id, UserRole.ADMIN)
    await set_user_role(db_session, super_id, UserRole.SUPER_ADMIN)

    fake_id = uuid4()

    # Chưa đăng nhập -> 401
    assert (await client.get(MOD_COMMENT_PREFIX)).status_code == 401
    assert (await client.delete(f"{MOD_COMMENT_PREFIX}/{fake_id}")).status_code == 401

    # USER bị chặn toàn bộ -> 403
    assert (
        await client.get(MOD_COMMENT_PREFIX, headers=user_headers)
    ).status_code == 403
    assert (
        await client.delete(f"{MOD_COMMENT_PREFIX}/{fake_id}", headers=user_headers)
    ).status_code == 403

    # ADMIN và SUPER_ADMIN: chỉ được xem (GET -> 200), không được ẩn bình luận (DELETE -> 403)
    for headers in (admin_headers, super_headers):
        assert (
            await client.get(MOD_COMMENT_PREFIX, headers=headers)
        ).status_code == 200
        assert (
            await client.delete(f"{MOD_COMMENT_PREFIX}/{fake_id}", headers=headers)
        ).status_code == 403


@pytest.mark.asyncio
async def test_list_moderation_comments_search_filter_and_pagination(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, owner_id = await register_and_login(client, db_session, OWNER_DATA)
    author_headers, author_id = await register_and_login(
        client, db_session, AUTHOR_DATA
    )
    reporter_headers, _ = await register_and_login(client, db_session, REPORTER_DATA)
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_DATA)
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)

    vid_1 = await create_video_id(client, owner_headers, caption="Video 1")
    vid_2 = await create_video_id(client, owner_headers, caption="Video 2")
    await publish_video(db_session, vid_1)
    await publish_video(db_session, vid_2)

    cmt_1_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{vid_1}/comments",
            json={"content": "Spam quang cao"},
            headers=author_headers,
        )
    ).json()["id"]
    cmt_2_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{vid_2}/comments",
            json={"content": "Tin gia sai su that"},
            headers=owner_headers,
        )
    ).json()["id"]
    # Bình luận không bị báo cáo -> không xuất hiện trong hàng đợi
    await client.post(
        f"{VIDEO_PREFIX}/{vid_1}/comments",
        json={"content": "Binh luan binh thuong"},
        headers=author_headers,
    )

    assert (
        await client.post(
            f"{COMMENT_PREFIX}/{cmt_1_id}/reports",
            json={
                "violation_type": VideoViolationType.MISLEADING_ADVERTISING.value,
                "detail": "Quang cao rac",
            },
            headers=reporter_headers,
        )
    ).status_code == 201
    assert (
        await client.post(
            f"{COMMENT_PREFIX}/{cmt_2_id}/reports",
            json={
                "violation_type": VideoViolationType.FAKE_NEWS_OR_MISINFORMATION.value,
                "detail": "Thong tin sai lech",
            },
            headers=reporter_headers,
        )
    ).status_code == 201

    # Mặc định status=OPEN trả về đủ 2 bình luận bị báo cáo
    res_all = await client.get(MOD_COMMENT_PREFIX, headers=mod_headers)
    assert res_all.status_code == 200
    assert res_all.json()["total"] == 2
    assert {c["id"] for c in res_all.json()["items"]} == {cmt_1_id, cmt_2_id}

    # Filter theo violation_type, video_id, author_id, search
    res_type = await client.get(
        MOD_COMMENT_PREFIX,
        params={"violation_type": VideoViolationType.MISLEADING_ADVERTISING.value},
        headers=mod_headers,
    )
    assert res_type.status_code == 200
    assert [c["id"] for c in res_type.json()["items"]] == [cmt_1_id]

    res_vid_author = await client.get(
        MOD_COMMENT_PREFIX,
        params={"video_id": str(vid_2), "author_id": owner_id},
        headers=mod_headers,
    )
    assert res_vid_author.status_code == 200
    assert [c["id"] for c in res_vid_author.json()["items"]] == [cmt_2_id]

    res_search = await client.get(
        MOD_COMMENT_PREFIX,
        params={"search": "quang cao"},
        headers=mod_headers,
    )
    assert res_search.status_code == 200
    assert [c["id"] for c in res_search.json()["items"]] == [cmt_1_id]

    # Phân trang & validation query params
    res_page = await client.get(
        MOD_COMMENT_PREFIX,
        params={"page": 1, "page_size": 1},
        headers=mod_headers,
    )
    assert res_page.status_code == 200
    assert res_page.json()["total"] == 2
    assert res_page.json()["total_pages"] == 2
    assert len(res_page.json()["items"]) == 1

    assert (
        await client.get(MOD_COMMENT_PREFIX, params={"page": 0}, headers=mod_headers)
    ).status_code == 422
    assert (
        await client.get(
            MOD_COMMENT_PREFIX, params={"page_size": 101}, headers=mod_headers
        )
    ).status_code == 422


@pytest.mark.asyncio
async def test_delete_moderation_comment_cascade_and_resolve_reports(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    author_headers, _ = await register_and_login(client, db_session, AUTHOR_DATA)
    reporter_headers, _ = await register_and_login(client, db_session, REPORTER_DATA)
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_DATA)
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)

    video_id = await create_video_id(client, owner_headers)
    video = await publish_video(db_session, video_id)

    root_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments",
            json={"content": "Root vi pham"},
            headers=author_headers,
        )
    ).json()["id"]
    reply_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments",
            json={"content": "Reply vi pham", "parent_id": root_id},
            headers=owner_headers,
        )
    ).json()["id"]

    # Report cả root lẫn reply
    for cmt_id in (root_id, reply_id):
        assert (
            await client.post(
                f"{COMMENT_PREFIX}/{cmt_id}/reports",
                json={
                    "violation_type": VideoViolationType.HARASSMENT_OR_DEFAMATION.value
                },
                headers=reporter_headers,
            )
        ).status_code == 201

    # Comment không tồn tại -> 404
    assert (
        await client.delete(f"{MOD_COMMENT_PREFIX}/{uuid4()}", headers=mod_headers)
    ).status_code == 404

    # Moderator ẩn bình luận gốc -> 200, soft-delete cả root & reply, cập nhật count và resolve open reports
    res_del = await client.delete(
        f"{MOD_COMMENT_PREFIX}/{root_id}", headers=mod_headers
    )
    assert res_del.status_code == 200

    root_db = await db_session.get(VideoComment, UUID(root_id))
    reply_db = await db_session.get(VideoComment, UUID(reply_id))
    await db_session.refresh(root_db)
    await db_session.refresh(reply_db)
    await db_session.refresh(video)

    assert root_db.deleted_at is not None
    assert root_db.reply_count == 0
    assert reply_db.deleted_at is not None
    assert video.comment_count == 0

    reports = (
        (
            await db_session.execute(
                select(VideoCommentReport).where(
                    VideoCommentReport.comment_id.in_([UUID(root_id), UUID(reply_id)])
                )
            )
        )
        .scalars()
        .all()
    )
    assert len(reports) == 2
    assert all(r.status == ReportStatus.RESOLVED for r in reports)

    # Xóa lại lần nữa -> 404
    assert (
        await client.delete(f"{MOD_COMMENT_PREFIX}/{root_id}", headers=mod_headers)
    ).status_code == 404


@pytest.mark.asyncio
async def test_moderator_cannot_delete_own_reported_comment(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    reporter_headers, _ = await register_and_login(client, db_session, REPORTER_DATA)
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_DATA)
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)

    video_id = await create_video_id(client, owner_headers, caption="Comment mod test")
    await publish_video(db_session, video_id)

    cmt_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments",
            json={"content": "Binh luan cua moderator"},
            headers=mod_headers,
        )
    ).json()["id"]
    assert (
        await client.post(
            f"{COMMENT_PREFIX}/{cmt_id}/reports",
            json={"violation_type": VideoViolationType.HARASSMENT_OR_DEFAMATION.value},
            headers=reporter_headers,
        )
    ).status_code == 201

    res_del = await client.delete(
        f"{MOD_COMMENT_PREFIX}/{cmt_id}", headers=mod_headers
    )
    assert res_del.status_code == 403
    assert "chính mình" in res_del.json()["detail"]

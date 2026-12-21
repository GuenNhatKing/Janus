from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from helpers import (
    COMMENT_PREFIX,
    VIDEO_PREFIX,
    create_video_id,
    make_user_data,
    register_and_login,
)
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import UserRole, VideoStatus, VideoVisibility
from app.models.user import User
from app.models.video import Video
from app.models.video_comment import VideoComment

OWNER_DATA = make_user_data("owneruser", "owner@example.com", "Owner User")
USER_DATA = make_user_data("commenter", "commenter@example.com", "Comment User")
ADMIN_DATA = make_user_data("adminuser", "admin@example.com", "Admin User")


async def publish_video(db_session: AsyncSession, video_id: UUID) -> Video:
    video = await db_session.get(Video, video_id)
    video.status = VideoStatus.PUBLISHED
    video.published_at = datetime.now(timezone.utc)
    await db_session.commit()
    return video


@pytest.mark.asyncio
async def test_create_and_list_video_comments(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    user_headers, user_id = await register_and_login(client, db_session, USER_DATA)

    video_id = await create_video_id(client, owner_headers, caption="Main Video")
    other_video_id = await create_video_id(client, owner_headers, caption="Other Video")
    disabled_video_id = await create_video_id(
        client, owner_headers, caption="No Comments", allow_comments=False
    )

    # Chưa đăng nhập -> 401 khi tạo comment
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments", json={"content": "Hello"}
        )
    ).status_code == 401

    # Video chưa publish -> user khác nhận 404
    assert (await client.get(f"{VIDEO_PREFIX}/{video_id}/comments")).status_code == 404
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments",
            json={"content": "Hello"},
            headers=user_headers,
        )
    ).status_code == 404

    video = await publish_video(db_session, video_id)
    await publish_video(db_session, other_video_id)
    await publish_video(db_session, disabled_video_id)

    # Video tắt bình luận -> 403
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{disabled_video_id}/comments",
            json={"content": "Hello"},
            headers=user_headers,
        )
    ).status_code == 403

    # Validation lỗi: content rỗng/khoảng trắng hoặc field thừa -> 422
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments",
            json={"content": "   "},
            headers=user_headers,
        )
    ).status_code == 422
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments",
            json={"content": "Valid", "extra": 1},
            headers=user_headers,
        )
    ).status_code == 422

    # Tạo 2 bình luận gốc -> 201
    res_root_1 = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/comments",
        json={"content": "  Binh luan goc 1  "},
        headers=user_headers,
    )
    assert res_root_1.status_code == 201
    root_1 = res_root_1.json()
    assert root_1["content"] == "Binh luan goc 1"
    assert root_1["author_id"] == user_id
    assert root_1["parent_id"] is None

    res_root_2 = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/comments",
        json={"content": "Binh luan goc 2"},
        headers=owner_headers,
    )
    assert res_root_2.status_code == 201

    # Tạo bình luận gốc ở video khác để test parent sai video
    other_root_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{other_video_id}/comments",
            json={"content": "Other video root"},
            headers=owner_headers,
        )
    ).json()["id"]

    # parent_id không tồn tại -> 404
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments",
            json={"content": "Reply", "parent_id": str(uuid4())},
            headers=user_headers,
        )
    ).status_code == 404

    # parent_id thuộc video khác -> 400
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments",
            json={"content": "Reply", "parent_id": other_root_id},
            headers=user_headers,
        )
    ).status_code == 400

    # Trả lời bình luận gốc hợp lệ -> 201, tăng comment_count và reply_count
    res_reply = await client.post(
        f"{VIDEO_PREFIX}/{video_id}/comments",
        json={"content": "Tra loi 1", "parent_id": root_1["id"]},
        headers=owner_headers,
    )
    assert res_reply.status_code == 201
    reply_1 = res_reply.json()
    assert reply_1["parent_id"] == root_1["id"]

    # Trả lời lồng vào một reply (không phải bình luận gốc) -> 400
    assert (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments",
            json={"content": "Nested reply", "parent_id": reply_1["id"]},
            headers=user_headers,
        )
    ).status_code == 400

    await db_session.refresh(video)
    assert video.comment_count == 3
    root_1_db = await db_session.get(VideoComment, UUID(root_1["id"]))
    assert root_1_db.reply_count == 1

    # GET danh sách bình luận gốc có phân trang (chỉ trả về 2 root, không gồm reply)
    res_list = await client.get(
        f"{VIDEO_PREFIX}/{video_id}/comments",
        params={"page": 1, "page_size": 1},
    )
    assert res_list.status_code == 200
    body = res_list.json()
    assert body["total"] == 2
    assert body["total_pages"] == 2
    assert len(body["items"]) == 1

    # Query params phân trang lỗi -> 422
    assert (
        await client.get(f"{VIDEO_PREFIX}/{video_id}/comments", params={"page": 0})
    ).status_code == 422


@pytest.mark.asyncio
async def test_get_comment_replies_pagination_and_visibility(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    user_headers, _ = await register_and_login(client, db_session, USER_DATA)

    video_id = await create_video_id(client, owner_headers)
    video = await publish_video(db_session, video_id)

    root_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments",
            json={"content": "Root"},
            headers=owner_headers,
        )
    ).json()["id"]

    reply_1_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments",
            json={"content": "Reply 1", "parent_id": root_id},
            headers=user_headers,
        )
    ).json()["id"]
    await client.post(
        f"{VIDEO_PREFIX}/{video_id}/comments",
        json={"content": "Reply 2", "parent_id": root_id},
        headers=owner_headers,
    )

    # Comment không tồn tại -> 404
    assert (await client.get(f"{COMMENT_PREFIX}/{uuid4()}/replies")).status_code == 404

    # Lấy replies của một reply -> 400
    assert (
        await client.get(f"{COMMENT_PREFIX}/{reply_1_id}/replies")
    ).status_code == 400

    # Phân trang replies -> 200
    res_replies = await client.get(
        f"{COMMENT_PREFIX}/{root_id}/replies",
        params={"page": 1, "page_size": 1},
    )
    assert res_replies.status_code == 200
    body = res_replies.json()
    assert body["total"] == 2
    assert body["total_pages"] == 2
    assert len(body["items"]) == 1

    # Chuyển video sang PRIVATE -> khách/user khác nhận 404, owner vẫn xem được
    video.visibility = VideoVisibility.PRIVATE
    await db_session.commit()

    assert (await client.get(f"{COMMENT_PREFIX}/{root_id}/replies")).status_code == 404
    assert (
        await client.get(f"{COMMENT_PREFIX}/{root_id}/replies", headers=user_headers)
    ).status_code == 404
    assert (
        await client.get(f"{COMMENT_PREFIX}/{root_id}/replies", headers=owner_headers)
    ).status_code == 200


@pytest.mark.asyncio
async def test_update_and_delete_comment_permissions_and_counts(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    user_headers, _ = await register_and_login(client, db_session, USER_DATA)
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)

    admin_user = await db_session.get(User, UUID(admin_id))
    admin_user.role = UserRole.ADMIN
    await db_session.commit()

    video_id = await create_video_id(client, owner_headers)
    video = await publish_video(db_session, video_id)

    root_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments",
            json={"content": "Root comment"},
            headers=user_headers,
        )
    ).json()["id"]
    reply_1_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments",
            json={"content": "Reply 1", "parent_id": root_id},
            headers=user_headers,
        )
    ).json()["id"]
    reply_2_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments",
            json={"content": "Reply 2", "parent_id": root_id},
            headers=owner_headers,
        )
    ).json()["id"]

    # Chưa đăng nhập -> 401
    assert (
        await client.patch(f"{COMMENT_PREFIX}/{root_id}", json={"content": "Edit"})
    ).status_code == 401
    assert (await client.delete(f"{COMMENT_PREFIX}/{root_id}")).status_code == 401

    # Comment không tồn tại -> 404
    assert (
        await client.patch(
            f"{COMMENT_PREFIX}/{uuid4()}",
            json={"content": "Edit"},
            headers=user_headers,
        )
    ).status_code == 404
    assert (
        await client.delete(f"{COMMENT_PREFIX}/{uuid4()}", headers=user_headers)
    ).status_code == 404

    # Không phải author (kể cả owner video hay admin) sửa bình luận -> 403
    assert (
        await client.patch(
            f"{COMMENT_PREFIX}/{root_id}",
            json={"content": "Hack"},
            headers=owner_headers,
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"{COMMENT_PREFIX}/{root_id}",
            json={"content": "Admin edit"},
            headers=admin_headers,
        )
    ).status_code == 403

    # Validation lỗi khi sửa -> 422
    assert (
        await client.patch(
            f"{COMMENT_PREFIX}/{root_id}",
            json={"content": "   "},
            headers=user_headers,
        )
    ).status_code == 422

    # Author sửa bình luận thành công -> 200
    res_patch = await client.patch(
        f"{COMMENT_PREFIX}/{root_id}",
        json={"content": "  Root edited  "},
        headers=user_headers,
    )
    assert res_patch.status_code == 200
    assert res_patch.json()["content"] == "Root edited"

    # Người khác (không phải author, không phải admin) xóa bình luận -> 403
    assert (
        await client.delete(f"{COMMENT_PREFIX}/{root_id}", headers=owner_headers)
    ).status_code == 403

    # Author tự xóa reply_1 -> 200, giảm reply_count của root và comment_count của video
    res_del_reply = await client.delete(
        f"{COMMENT_PREFIX}/{reply_1_id}", headers=user_headers
    )
    assert res_del_reply.status_code == 200

    root_db = await db_session.get(VideoComment, UUID(root_id))
    await db_session.refresh(root_db)
    await db_session.refresh(video)
    assert root_db.reply_count == 1
    assert video.comment_count == 2

    # Admin xóa bình luận gốc -> 200, soft-delete cả root lẫn reply_2 còn lại
    res_del_root = await client.delete(
        f"{COMMENT_PREFIX}/{root_id}", headers=admin_headers
    )
    assert res_del_root.status_code == 200

    await db_session.refresh(root_db)
    reply_2_db = await db_session.get(VideoComment, UUID(reply_2_id))
    await db_session.refresh(video)
    assert root_db.deleted_at is not None
    assert root_db.reply_count == 0
    assert reply_2_db.deleted_at is not None
    assert video.comment_count == 0

    # Bình luận đã xóa -> 404
    assert (await client.get(f"{COMMENT_PREFIX}/{root_id}/replies")).status_code == 404


@pytest.mark.asyncio
async def test_like_and_unlike_comment(client: AsyncClient, db_session: AsyncSession):
    owner_headers, _ = await register_and_login(client, db_session, OWNER_DATA)
    user_headers, _ = await register_and_login(client, db_session, USER_DATA)

    video_id = await create_video_id(client, owner_headers)
    video = await publish_video(db_session, video_id)

    comment_id = (
        await client.post(
            f"{VIDEO_PREFIX}/{video_id}/comments",
            json={"content": "Nice video"},
            headers=owner_headers,
        )
    ).json()["id"]

    # Chưa đăng nhập -> 401
    assert (await client.put(f"{COMMENT_PREFIX}/{comment_id}/like")).status_code == 401
    assert (
        await client.delete(f"{COMMENT_PREFIX}/{comment_id}/like")
    ).status_code == 401

    # Comment không tồn tại -> 404
    assert (
        await client.put(f"{COMMENT_PREFIX}/{uuid4()}/like", headers=user_headers)
    ).status_code == 404

    # Like & like lại lần 2 (idempotent) -> like_count = 1
    assert (
        await client.put(f"{COMMENT_PREFIX}/{comment_id}/like", headers=user_headers)
    ).status_code == 200
    assert (
        await client.put(f"{COMMENT_PREFIX}/{comment_id}/like", headers=user_headers)
    ).status_code == 200

    comment_db = await db_session.get(VideoComment, UUID(comment_id))
    await db_session.refresh(comment_db)
    assert comment_db.like_count == 1

    # Unlike & unlike lại lần 2 (idempotent) -> like_count = 0
    assert (
        await client.delete(f"{COMMENT_PREFIX}/{comment_id}/like", headers=user_headers)
    ).status_code == 200
    assert (
        await client.delete(f"{COMMENT_PREFIX}/{comment_id}/like", headers=user_headers)
    ).status_code == 200

    await db_session.refresh(comment_db)
    assert comment_db.like_count == 0

    # Video chuyển sang PRIVATE -> user khác like nhận 404
    video.visibility = VideoVisibility.PRIVATE
    await db_session.commit()
    assert (
        await client.put(f"{COMMENT_PREFIX}/{comment_id}/like", headers=user_headers)
    ).status_code == 404

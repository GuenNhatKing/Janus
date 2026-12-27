from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from helpers import (
    USER_PREFIX,
    VIDEO_PREFIX,
    create_video_id,
    make_user_data,
    register_and_login,
)
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import (
    AppealStatus,
    ReportStatus,
    VideoStatus,
    VideoViolationType,
    VideoVisibility,
)
from app.models.user import User
from app.models.video import Video

ALICE_DATA = make_user_data("aliceuser", "alice@example.com", "Alice Nguyen")
BOB_DATA = make_user_data("bobuser", "bob@example.com", "Bob Tran")
CHARLIE_DATA = make_user_data("charlieuser", "charlie@example.com", "Charlie Le")


@pytest.mark.asyncio
async def test_follow_unfollow_and_lists_pagination(
    client: AsyncClient, db_session: AsyncSession
):
    alice_headers, alice_id = await register_and_login(client, db_session, ALICE_DATA)
    _, bob_id = await register_and_login(client, db_session, BOB_DATA)
    _, charlie_id = await register_and_login(client, db_session, CHARLIE_DATA)

    # Chưa đăng nhập -> 401
    assert (await client.put(f"{USER_PREFIX}/{bob_id}/follow")).status_code == 401
    assert (await client.delete(f"{USER_PREFIX}/{bob_id}/follow")).status_code == 401

    # Tự follow / unfollow chính mình -> 400
    assert (
        await client.put(f"{USER_PREFIX}/{alice_id}/follow", headers=alice_headers)
    ).status_code == 400
    assert (
        await client.delete(f"{USER_PREFIX}/{alice_id}/follow", headers=alice_headers)
    ).status_code == 400

    # Follow / xem danh sách của user không tồn tại -> 404
    missing_id = uuid4()
    assert (
        await client.put(f"{USER_PREFIX}/{missing_id}/follow", headers=alice_headers)
    ).status_code == 404
    assert (
        await client.get(f"{USER_PREFIX}/{missing_id}/followings")
    ).status_code == 404
    assert (
        await client.get(f"{USER_PREFIX}/{missing_id}/followers")
    ).status_code == 404

    # Alice follow Bob (idempotent) và Charlie -> 204
    assert (
        await client.put(f"{USER_PREFIX}/{bob_id}/follow", headers=alice_headers)
    ).status_code == 204
    assert (
        await client.put(f"{USER_PREFIX}/{bob_id}/follow", headers=alice_headers)
    ).status_code == 204
    assert (
        await client.put(f"{USER_PREFIX}/{charlie_id}/follow", headers=alice_headers)
    ).status_code == 204

    # GET followings của Alice có phân trang
    res_followings = await client.get(
        f"{USER_PREFIX}/{alice_id}/followings",
        params={"page": 1, "page_size": 1},
    )
    assert res_followings.status_code == 200
    body = res_followings.json()
    assert body["total"] == 2
    assert body["page"] == 1
    assert body["page_size"] == 1
    assert body["total_pages"] == 2
    assert len(body["items"]) == 1
    assert "email" not in body["items"][0]

    # GET followers của Bob -> có Alice (khách thấy is_following=False)
    res_followers = await client.get(f"{USER_PREFIX}/{bob_id}/followers")
    assert res_followers.status_code == 200
    assert [u["id"] for u in res_followers.json()["items"]] == [alice_id]
    assert res_followers.json()["items"][0]["is_following"] is False

    # Tìm kiếm trong followings theo username, display_name, khoảng trắng, không khớp
    res_search_username = await client.get(
        f"{USER_PREFIX}/{alice_id}/followings",
        params={"search": "CHARLIE"},
        headers=alice_headers,
    )
    assert res_search_username.status_code == 200
    search_items = res_search_username.json()["items"]
    assert [u["id"] for u in search_items] == [charlie_id]
    assert search_items[0]["is_following"] is True

    res_search_name = await client.get(
        f"{USER_PREFIX}/{alice_id}/followings",
        params={"search": "tran"},
        headers=alice_headers,
    )
    assert res_search_name.status_code == 200
    assert [u["id"] for u in res_search_name.json()["items"]] == [bob_id]
    assert res_search_name.json()["items"][0]["is_following"] is True

    res_search_blank = await client.get(
        f"{USER_PREFIX}/{alice_id}/followings",
        params={"search": "   "},
        headers=alice_headers,
    )
    assert res_search_blank.status_code == 200
    assert res_search_blank.json()["total"] == 2

    res_search_none = await client.get(
        f"{USER_PREFIX}/{alice_id}/followings",
        params={"search": "nonexistent"},
    )
    assert res_search_none.status_code == 200
    assert res_search_none.json()["total"] == 0
    assert res_search_none.json()["items"] == []

    # Tìm kiếm trên followers của Bob
    res_follower_search = await client.get(
        f"{USER_PREFIX}/{bob_id}/followers",
        params={"search": "nguyen"},
    )
    assert res_follower_search.status_code == 200
    assert [u["id"] for u in res_follower_search.json()["items"]] == [alice_id]

    res_follower_empty = await client.get(
        f"{USER_PREFIX}/{bob_id}/followers",
        params={"search": "charlie"},
    )
    assert res_follower_empty.status_code == 200
    assert res_follower_empty.json()["total"] == 0

    # Query params phân trang không hợp lệ -> 422
    assert (
        await client.get(f"{USER_PREFIX}/{alice_id}/followings", params={"page": 0})
    ).status_code == 422
    assert (
        await client.get(f"{USER_PREFIX}/{bob_id}/followers", params={"page_size": 101})
    ).status_code == 422

    # Unfollow Bob (idempotent) -> 204, Bob không còn follower nào
    assert (
        await client.delete(f"{USER_PREFIX}/{bob_id}/follow", headers=alice_headers)
    ).status_code == 204
    assert (
        await client.delete(f"{USER_PREFIX}/{bob_id}/follow", headers=alice_headers)
    ).status_code == 204

    res_followers_after = await client.get(f"{USER_PREFIX}/{bob_id}/followers")
    assert res_followers_after.status_code == 200
    assert res_followers_after.json()["total"] == 0

    # User bị inactive -> follow/unfollow trả về 404
    bob = await db_session.get(User, UUID(bob_id))
    bob.is_active = False
    await db_session.commit()
    assert (
        await client.put(f"{USER_PREFIX}/{bob_id}/follow", headers=alice_headers)
    ).status_code == 404


@pytest.mark.asyncio
async def test_my_liked_videos_and_bookmarks_pagination(
    client: AsyncClient, db_session: AsyncSession
):
    # Chưa đăng nhập -> 401
    assert (await client.get(f"{USER_PREFIX}/me/liked-videos")).status_code == 401
    assert (await client.get(f"{USER_PREFIX}/me/bookmarks")).status_code == 401

    owner_headers, _ = await register_and_login(client, db_session, ALICE_DATA)
    viewer_headers, _ = await register_and_login(client, db_session, BOB_DATA)

    vid_1 = await create_video_id(client, owner_headers, caption="Video 1")
    vid_2 = await create_video_id(client, owner_headers, caption="Video 2")
    vid_3 = await create_video_id(client, owner_headers, caption="Video 3")

    for vid_id in (vid_1, vid_2, vid_3):
        video = await db_session.get(Video, vid_id)
        video.status = VideoStatus.PUBLISHED
        video.published_at = datetime.now(timezone.utc)
    await db_session.commit()

    # Viewer like & bookmark cả 3 video
    for vid_id in (vid_1, vid_2, vid_3):
        assert (
            await client.put(f"{VIDEO_PREFIX}/{vid_id}/like", headers=viewer_headers)
        ).status_code in (200, 204)
        assert (
            await client.put(
                f"{VIDEO_PREFIX}/{vid_id}/bookmark", headers=viewer_headers
            )
        ).status_code in (200, 204)

    # Chuyển Video 3 sang PRIVATE -> phải bị ẩn khỏi danh sách của viewer
    video_3 = await db_session.get(Video, vid_3)
    video_3.visibility = VideoVisibility.PRIVATE
    await db_session.commit()

    # Kiểm tra /me/liked-videos với phân trang (chỉ còn 2 video visible)
    res_liked = await client.get(
        f"{USER_PREFIX}/me/liked-videos",
        params={"page": 1, "page_size": 1},
        headers=viewer_headers,
    )
    assert res_liked.status_code == 200
    liked_body = res_liked.json()
    assert liked_body["total"] == 2
    assert liked_body["total_pages"] == 2
    assert len(liked_body["items"]) == 1

    # Kiểm tra /me/bookmarks với phân trang
    res_bookmarks = await client.get(
        f"{USER_PREFIX}/me/bookmarks",
        params={"page": 1, "page_size": 1},
        headers=viewer_headers,
    )
    assert res_bookmarks.status_code == 200
    bm_body = res_bookmarks.json()
    assert bm_body["total"] == 2
    assert bm_body["total_pages"] == 2
    assert len(bm_body["items"]) == 1

    # Query params phân trang không hợp lệ -> 422
    assert (
        await client.get(
            f"{USER_PREFIX}/me/liked-videos",
            params={"page": 0},
            headers=viewer_headers,
        )
    ).status_code == 422
    assert (
        await client.get(
            f"{USER_PREFIX}/me/bookmarks",
            params={"page_size": 101},
            headers=viewer_headers,
        )
    ).status_code == 422


@pytest.mark.asyncio
async def test_my_reports_and_appeals_pagination(
    client: AsyncClient, db_session: AsyncSession
):
    # Chưa đăng nhập -> 401
    assert (await client.get(f"{USER_PREFIX}/me/reports")).status_code == 401
    assert (await client.get(f"{USER_PREFIX}/me/appeals")).status_code == 401

    owner_headers, _ = await register_and_login(client, db_session, ALICE_DATA)
    reporter_headers, _ = await register_and_login(client, db_session, BOB_DATA)

    pub_1 = await create_video_id(client, owner_headers, caption="Pub 1")
    pub_2 = await create_video_id(client, owner_headers, caption="Pub 2")
    rej_1 = await create_video_id(client, owner_headers, caption="Rej 1")
    rej_2 = await create_video_id(client, owner_headers, caption="Rej 2")

    for vid_id in (pub_1, pub_2):
        video = await db_session.get(Video, vid_id)
        video.status = VideoStatus.PUBLISHED
        video.published_at = datetime.now(timezone.utc)

    for vid_id in (rej_1, rej_2):
        video = await db_session.get(Video, vid_id)
        video.status = VideoStatus.REJECTED

    await db_session.commit()

    # Bob report 2 video của Alice
    for vid_id in (pub_1, pub_2):
        res_rep = await client.post(
            f"{VIDEO_PREFIX}/{vid_id}/reports",
            json={
                "violation_type": VideoViolationType.COPYRIGHT_INFRINGEMENT.value,
                "detail": "Vi pham ban quyen",
            },
            headers=reporter_headers,
        )
        assert res_rep.status_code == 201

    # Alice gửi appeal cho 2 video bị REJECTED
    for vid_id in (rej_1, rej_2):
        res_app = await client.post(
            f"{VIDEO_PREFIX}/{vid_id}/appeals",
            json={"detail": "Khieu nai video bi tu choi"},
            headers=owner_headers,
        )
        assert res_app.status_code == 201

    # /me/reports của Bob có 2 report, phân trang page_size=1
    res_my_reports = await client.get(
        f"{USER_PREFIX}/me/reports",
        params={"page": 1, "page_size": 1},
        headers=reporter_headers,
    )
    assert res_my_reports.status_code == 200
    rep_body = res_my_reports.json()
    assert rep_body["total"] == 2
    assert rep_body["total_pages"] == 2
    assert len(rep_body["items"]) == 1
    assert rep_body["items"][0]["status"] == ReportStatus.OPEN.value

    # Alice không có report nào
    res_owner_reports = await client.get(
        f"{USER_PREFIX}/me/reports", headers=owner_headers
    )
    assert res_owner_reports.status_code == 200
    assert res_owner_reports.json()["total"] == 0

    # /me/appeals của Alice có 2 appeal, phân trang page_size=1
    res_my_appeals = await client.get(
        f"{USER_PREFIX}/me/appeals",
        params={"page": 1, "page_size": 1},
        headers=owner_headers,
    )
    assert res_my_appeals.status_code == 200
    app_body = res_my_appeals.json()
    assert app_body["total"] == 2
    assert app_body["total_pages"] == 2
    assert len(app_body["items"]) == 1
    assert app_body["items"][0]["status"] == AppealStatus.OPEN.value

    res_video_appeal = await client.get(
        f"{USER_PREFIX}/me/appeals",
        params={"video_id": rej_1},
        headers=owner_headers,
    )
    assert res_video_appeal.status_code == 200
    video_appeal_body = res_video_appeal.json()
    assert video_appeal_body["total"] == 1
    assert video_appeal_body["items"][0]["video_id"] == str(rej_1)

    # Bob không có appeal nào
    res_bob_appeals = await client.get(
        f"{USER_PREFIX}/me/appeals", headers=reporter_headers
    )
    assert res_bob_appeals.status_code == 200
    assert res_bob_appeals.json()["total"] == 0

    # Validation phân trang cho /me/reports và /me/appeals -> 422
    assert (
        await client.get(
            f"{USER_PREFIX}/me/reports",
            params={"page": 0},
            headers=reporter_headers,
        )
    ).status_code == 422
    assert (
        await client.get(
            f"{USER_PREFIX}/me/appeals",
            params={"page_size": 101},
            headers=owner_headers,
        )
    ).status_code == 422

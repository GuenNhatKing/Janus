from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import VideoStatus, VideoVisibility
from app.models.user import User
from app.models.video import Video

AUTH_PREFIX = "/api/v1/auth"
USER_PREFIX = "/api/v1/users"
VIDEO_PREFIX = "/api/v1/videos"

USER_1_DATA = {
    "email": "alice@example.com",
    "username": "aliceuser",
    "display_name": "Alice Nguyen",
    "password": "Password123!",
}

USER_2_DATA = {
    "email": "bob@example.com",
    "username": "bobuser",
    "display_name": "Bob Tran",
    "password": "Password123!",
}

USER_3_DATA = {
    "email": "charlie@example.com",
    "username": "charlieuser",
    "display_name": "Charlie Le",
    "password": "Password123!",
}

VIDEO_CREATE_PAYLOAD = {
    "mime_type": "video/mp4",
    "size_bytes": 1024 * 1024,
    "caption": "Video test",
    "description": "Mo ta video test",
    "visibility": VideoVisibility.PUBLIC.value,
    "allow_comments": True,
}


async def register_and_login(
    client: AsyncClient, user_data: dict
) -> tuple[dict[str, str], str]:
    reg_res = await client.post(f"{AUTH_PREFIX}/register", json=user_data)
    assert reg_res.status_code == 201
    user_id = reg_res.json()["id"]

    login_res = await client.post(
        f"{AUTH_PREFIX}/login",
        data={"username": user_data["username"], "password": user_data["password"]},
    )
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, user_id


async def create_video(
    client: AsyncClient, headers: dict[str, str], payload: dict = VIDEO_CREATE_PAYLOAD
):
    res = await client.post(f"{VIDEO_PREFIX}/", json=payload, headers=headers)
    assert res.status_code == 201
    return UUID(res.json()["video_id"])


@pytest.mark.asyncio
async def test_list_users_search_and_pagination(
    client: AsyncClient, db_session: AsyncSession
):
    _, alice_id = await register_and_login(client, USER_1_DATA)
    _, bob_id = await register_and_login(client, USER_2_DATA)
    _, charlie_id = await register_and_login(client, USER_3_DATA)

    # Ẩn Charlie bằng is_active=False để kiểm tra lọc user active
    charlie = await db_session.get(User, UUID(charlie_id))
    charlie.is_active = False
    await db_session.commit()

    # Phân trang cơ bản (chỉ tính 2 user active)
    res_page_1 = await client.get(f"{USER_PREFIX}/", params={"page": 1, "page_size": 1})
    assert res_page_1.status_code == 200
    body = res_page_1.json()
    assert body["total"] == 2
    assert body["page"] == 1
    assert body["page_size"] == 1
    assert body["total_pages"] == 2
    assert len(body["items"]) == 1
    assert "email" not in body["items"][0]

    # Tìm theo username và display_name (case-insensitive)
    res_search_username = await client.get(
        f"{USER_PREFIX}/", params={"search": "ALICE"}
    )
    assert res_search_username.status_code == 200
    assert [u["id"] for u in res_search_username.json()["items"]] == [alice_id]

    res_search_name = await client.get(f"{USER_PREFIX}/", params={"search": "tran"})
    assert res_search_name.status_code == 200
    assert [u["id"] for u in res_search_name.json()["items"]] == [bob_id]

    # Search chỉ có khoảng trắng -> bỏ qua, trả về đủ 2 user active
    res_blank = await client.get(f"{USER_PREFIX}/", params={"search": "   "})
    assert res_blank.status_code == 200
    assert res_blank.json()["total"] == 2

    # Query params không hợp lệ -> 422
    assert (await client.get(f"{USER_PREFIX}/", params={"page": 0})).status_code == 422
    assert (
        await client.get(f"{USER_PREFIX}/", params={"page_size": 101})
    ).status_code == 422


@pytest.mark.asyncio
async def test_get_me_auth(client: AsyncClient):
    # Chưa đăng nhập -> 401
    res_unauth = await client.get(f"{USER_PREFIX}/me")
    assert res_unauth.status_code == 401

    # Đã đăng nhập -> 200, có đầy đủ thông tin tài khoản (kể cả email)
    headers, user_id = await register_and_login(client, USER_1_DATA)
    res_me = await client.get(f"{USER_PREFIX}/me", headers=headers)
    assert res_me.status_code == 200
    body = res_me.json()
    assert body["id"] == user_id
    assert body["email"] == USER_1_DATA["email"]
    assert body["username"] == USER_1_DATA["username"]
    assert "password_hash" not in body


@pytest.mark.asyncio
async def test_update_me_flow_and_validation(client: AsyncClient):
    # Chưa đăng nhập -> 401
    assert (
        await client.patch(f"{USER_PREFIX}/me", json={"bio": "Hello"})
    ).status_code == 401

    alice_headers, _ = await register_and_login(client, USER_1_DATA)
    await register_and_login(client, USER_2_DATA)

    # Payload rỗng -> 200, giữ nguyên dữ liệu
    res_empty = await client.patch(f"{USER_PREFIX}/me", json={}, headers=alice_headers)
    assert res_empty.status_code == 200
    assert res_empty.json()["username"] == USER_1_DATA["username"]

    # Cập nhật hợp lệ (kiểm tra normalize username lowercase & display_name title case)
    res_ok = await client.patch(
        f"{USER_PREFIX}/me",
        json={
            "username": "  AliceNew  ",
            "display_name": "  alice nguyen updated ",
            "bio": "Backend developer",
            "avatar_url": "https://cdn.example.com/avatar.jpg",
        },
        headers=alice_headers,
    )
    assert res_ok.status_code == 200
    body = res_ok.json()
    assert body["username"] == "alicenew"
    assert body["display_name"] == "Alice Nguyen Updated"
    assert body["bio"] == "Backend developer"
    assert body["avatar_url"] == "https://cdn.example.com/avatar.jpg"

    # Giữ lại chính username hiện tại của mình -> 200
    res_same = await client.patch(
        f"{USER_PREFIX}/me",
        json={"username": "alicenew"},
        headers=alice_headers,
    )
    assert res_same.status_code == 200

    # Trùng username với user khác -> 409
    res_dup = await client.patch(
        f"{USER_PREFIX}/me",
        json={"username": USER_2_DATA["username"]},
        headers=alice_headers,
    )
    assert res_dup.status_code == 409

    # Field thừa bị chặn bởi extra="forbid" -> 422
    res_extra = await client.patch(
        f"{USER_PREFIX}/me",
        json={"email": "hack@example.com"},
        headers=alice_headers,
    )
    assert res_extra.status_code == 422

    # Username / display_name sai validator -> 422
    assert (
        await client.patch(
            f"{USER_PREFIX}/me",
            json={"username": "bad user!"},
            headers=alice_headers,
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"{USER_PREFIX}/me",
            json={"display_name": "Alice 123"},
            headers=alice_headers,
        )
    ).status_code == 422


@pytest.mark.asyncio
async def test_get_user_by_id(client: AsyncClient, db_session: AsyncSession):
    _, alice_id = await register_and_login(client, USER_1_DATA)
    _, bob_id = await register_and_login(client, USER_2_DATA)

    # User active -> 200, không lộ email
    res_ok = await client.get(f"{USER_PREFIX}/{alice_id}")
    assert res_ok.status_code == 200
    body = res_ok.json()
    assert body["id"] == alice_id
    assert body["username"] == USER_1_DATA["username"]
    assert "email" not in body

    # User không tồn tại -> 404
    assert (await client.get(f"{USER_PREFIX}/{uuid4()}")).status_code == 404

    # User bị soft-delete -> 404
    bob = await db_session.get(User, UUID(bob_id))
    bob.deleted_at = datetime.now(timezone.utc)
    await db_session.commit()
    assert (await client.get(f"{USER_PREFIX}/{bob_id}")).status_code == 404


@pytest.mark.asyncio
async def test_get_user_videos_search_filter_and_pagination(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, owner_id = await register_and_login(client, USER_1_DATA)
    other_headers, _ = await register_and_login(client, USER_2_DATA)

    pub_id = await create_video(
        client,
        owner_headers,
        {
            **VIDEO_CREATE_PAYLOAD,
            "caption": "FastAPI Tutorial",
            "description": "Huong dan Python",
        },
    )
    priv_id = await create_video(
        client,
        owner_headers,
        {
            **VIDEO_CREATE_PAYLOAD,
            "caption": "Private Draft",
            "visibility": VideoVisibility.PRIVATE.value,
        },
    )
    deleted_id = await create_video(
        client,
        owner_headers,
        {**VIDEO_CREATE_PAYLOAD, "caption": "Deleted Video"},
    )

    pub_video = await db_session.get(Video, pub_id)
    pub_video.status = VideoStatus.PUBLISHED
    pub_video.published_at = datetime.now(timezone.utc)

    deleted_video = await db_session.get(Video, deleted_id)
    deleted_video.status = VideoStatus.PUBLISHED
    deleted_video.deleted_at = datetime.now(timezone.utc)
    await db_session.commit()

    # User không tồn tại -> 404
    assert (await client.get(f"{USER_PREFIX}/{uuid4()}/videos")).status_code == 404

    # Khách hoặc user khác chỉ thấy video PUBLIC + PUBLISHED (bỏ qua private & deleted)
    res_guest = await client.get(f"{USER_PREFIX}/{owner_id}/videos")
    assert res_guest.status_code == 200
    assert [v["id"] for v in res_guest.json()["items"]] == [str(pub_id)]

    res_other = await client.get(
        f"{USER_PREFIX}/{owner_id}/videos", headers=other_headers
    )
    assert res_other.status_code == 200
    assert [v["id"] for v in res_other.json()["items"]] == [str(pub_id)]

    # Owner xem được cả public lẫn private (nhưng không thấy video đã xóa)
    res_owner = await client.get(
        f"{USER_PREFIX}/{owner_id}/videos", headers=owner_headers
    )
    assert res_owner.status_code == 200
    assert res_owner.json()["total"] == 2
    assert {v["id"] for v in res_owner.json()["items"]} == {str(pub_id), str(priv_id)}

    # Filter theo visibility & status cho owner
    res_priv = await client.get(
        f"{USER_PREFIX}/{owner_id}/videos",
        params={
            "visibility": VideoVisibility.PRIVATE.value,
            "status": VideoStatus.PROCESSING.value,
        },
        headers=owner_headers,
    )
    assert res_priv.status_code == 200
    assert [v["id"] for v in res_priv.json()["items"]] == [str(priv_id)]

    # Search theo caption/description và phân trang
    res_search = await client.get(
        f"{USER_PREFIX}/{owner_id}/videos",
        params={"search": "python"},
    )
    assert res_search.status_code == 200
    assert [v["id"] for v in res_search.json()["items"]] == [str(pub_id)]

    res_page = await client.get(
        f"{USER_PREFIX}/{owner_id}/videos",
        params={"page": 1, "page_size": 1},
        headers=owner_headers,
    )
    assert res_page.status_code == 200
    assert res_page.json()["total"] == 2
    assert res_page.json()["total_pages"] == 2
    assert len(res_page.json()["items"]) == 1

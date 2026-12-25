from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from helpers import (
    USER_PREFIX,
    create_video_id,
    make_user_data,
    register_and_login,
)
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    AVATAR_DOWNLOAD_URL_EXPIRES_IN,
    AVATAR_MAX_SIZE_BYTES,
    AVATAR_UPLOAD_URL_EXPIRES_IN,
)
from app.core.enums import VideoStatus, VideoVisibility
from app.models.user import User
from app.models.video import Video

USER_1_DATA = make_user_data("aliceuser", "alice@example.com", "Alice Nguyen")
USER_2_DATA = make_user_data("bobuser", "bob@example.com", "Bob Tran")
USER_3_DATA = make_user_data("charlieuser", "charlie@example.com", "Charlie Le")


@pytest.mark.asyncio
async def test_list_users_search_and_pagination(
    client: AsyncClient, db_session: AsyncSession
):
    _, alice_id = await register_and_login(client, db_session, USER_1_DATA)
    _, bob_id = await register_and_login(client, db_session, USER_2_DATA)
    _, charlie_id = await register_and_login(client, db_session, USER_3_DATA)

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
async def test_get_me_auth(client: AsyncClient, db_session: AsyncSession):
    # Chưa đăng nhập -> 401
    res_unauth = await client.get(f"{USER_PREFIX}/me")
    assert res_unauth.status_code == 401

    # Đã đăng nhập -> 200, có đầy đủ thông tin tài khoản (kể cả email)
    headers, user_id = await register_and_login(client, db_session, USER_1_DATA)
    res_me = await client.get(f"{USER_PREFIX}/me", headers=headers)
    assert res_me.status_code == 200
    body = res_me.json()
    assert body["id"] == user_id
    assert body["email"] == USER_1_DATA["email"]
    assert body["username"] == USER_1_DATA["username"]
    assert "password_hash" not in body


@pytest.mark.asyncio
async def test_update_me_flow_and_validation(
    client: AsyncClient, db_session: AsyncSession
):
    # Chưa đăng nhập -> 401
    assert (
        await client.patch(f"{USER_PREFIX}/me", json={"bio": "Hello"})
    ).status_code == 401

    alice_headers, _ = await register_and_login(client, db_session, USER_1_DATA)
    await register_and_login(client, db_session, USER_2_DATA)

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
        },
        headers=alice_headers,
    )
    assert res_ok.status_code == 200
    body = res_ok.json()
    assert body["username"] == "alicenew"
    assert body["display_name"] == "Alice Nguyen Updated"
    assert body["bio"] == "Backend developer"

    # Không cho phép sửa trực tiếp avatar_url qua PATCH /users/me
    res_avatar_forbidden = await client.patch(
        f"{USER_PREFIX}/me",
        json={"avatar_url": "https://cdn.example.com/avatar.jpg"},
        headers=alice_headers,
    )
    assert res_avatar_forbidden.status_code == 422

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
    alice_headers, alice_id = await register_and_login(client, db_session, USER_1_DATA)
    _, bob_id = await register_and_login(client, db_session, USER_2_DATA)

    # User active -> 200, không lộ email, khách thấy is_following=False
    res_ok = await client.get(f"{USER_PREFIX}/{alice_id}")
    assert res_ok.status_code == 200
    body = res_ok.json()
    assert body["id"] == alice_id
    assert body["username"] == USER_1_DATA["username"]
    assert body["is_following"] is False
    assert "email" not in body

    # Alice follow Bob -> kiểm tra is_following=True trên detail và list
    assert (
        await client.put(f"{USER_PREFIX}/{bob_id}/follow", headers=alice_headers)
    ).status_code == 204
    res_bob_auth = await client.get(
        f"{USER_PREFIX}/{bob_id}", headers=alice_headers
    )
    assert res_bob_auth.status_code == 200
    assert res_bob_auth.json()["is_following"] is True

    res_list_auth = await client.get(f"{USER_PREFIX}/", headers=alice_headers)
    assert res_list_auth.status_code == 200
    by_id = {item["id"]: item for item in res_list_auth.json()["items"]}
    assert by_id[bob_id]["is_following"] is True
    assert by_id[alice_id]["is_following"] is False

    # User không tồn tại -> 404
    assert (await client.get(f"{USER_PREFIX}/{uuid4()}")).status_code == 404

    # User bị soft-delete -> 404
    bob = await db_session.get(User, UUID(bob_id))
    bob.deleted_at = datetime.now(timezone.utc)
    await db_session.commit()
    assert (await client.get(f"{USER_PREFIX}/{bob_id}")).status_code == 404

    # User bị khóa (is_active=False) -> 404
    alice = await db_session.get(User, UUID(alice_id))
    alice.is_active = False
    await db_session.commit()
    assert (await client.get(f"{USER_PREFIX}/{alice_id}")).status_code == 404


@pytest.mark.asyncio
async def test_get_user_videos_search_filter_and_pagination(
    client: AsyncClient, db_session: AsyncSession
):
    owner_headers, owner_id = await register_and_login(client, db_session, USER_1_DATA)
    other_headers, _ = await register_and_login(client, db_session, USER_2_DATA)

    pub_id = await create_video_id(
        client,
        owner_headers,
        caption="FastAPI Tutorial",
        description="Huong dan Python",
    )
    priv_id = await create_video_id(
        client,
        owner_headers,
        caption="Private Draft",
        visibility=VideoVisibility.PRIVATE.value,
    )
    deleted_id = await create_video_id(
        client,
        owner_headers,
        caption="Deleted Video",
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
            "status": VideoStatus.UPLOADING.value,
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


@pytest.mark.asyncio
async def test_avatar_upload_url_flow_and_validation(
    client: AsyncClient, db_session: AsyncSession
):
    # Chưa đăng nhập -> 401
    assert (
        await client.post(
            f"{USER_PREFIX}/me/avatar/upload-url",
            json={"mime_type": "image/jpeg"},
        )
    ).status_code == 401

    headers, user_id = await register_and_login(client, db_session, USER_1_DATA)

    # mime_type không hợp lệ hoặc thừa field -> 422
    assert (
        await client.post(
            f"{USER_PREFIX}/me/avatar/upload-url",
            json={"mime_type": "image/gif"},
            headers=headers,
        )
    ).status_code == 422
    assert (
        await client.post(
            f"{USER_PREFIX}/me/avatar/upload-url",
            json={"mime_type": "image/jpeg", "storage_path": "evil/path.jpg"},
            headers=headers,
        )
    ).status_code == 422

    # Hợp lệ cho jpeg/png/webp -> không trả storage_path, ký URL trỏ tới update.{ext}
    for mime_type, ext in [
        ("image/jpeg", "jpg"),
        ("image/png", "png"),
        ("image/webp", "webp"),
    ]:
        res = await client.post(
            f"{USER_PREFIX}/me/avatar/upload-url",
            json={"mime_type": mime_type},
            headers=headers,
        )
        assert res.status_code == 200
        body = res.json()
        assert set(body.keys()) == {"upload_url", "expires_in"}
        assert body["expires_in"] == AVATAR_UPLOAD_URL_EXPIRES_IN
        assert (
            body["upload_url"]
            == f"https://fake-storage.local/upload/avatars/{user_id}/update.{ext}"
            f"?ct={mime_type}&exp={AVATAR_UPLOAD_URL_EXPIRES_IN}"
        )


@pytest.mark.asyncio
async def test_avatar_complete_upload_validation_and_staging_flow(
    client: AsyncClient, db_session: AsyncSession, fake_storage
):
    # Chưa đăng nhập -> 401
    assert (
        await client.post(
            f"{USER_PREFIX}/me/avatar/complete-upload",
            json={"mime_type": "image/jpeg"},
        )
    ).status_code == 401

    headers, user_id = await register_and_login(client, db_session, USER_1_DATA)
    update_jpg = f"avatars/{user_id}/update.jpg"
    current_jpg = f"avatars/{user_id}/current.jpg"
    update_png = f"avatars/{user_id}/update.png"
    current_png = f"avatars/{user_id}/current.png"

    # Không nhận path từ client / mime_type sai -> 422
    assert (
        await client.post(
            f"{USER_PREFIX}/me/avatar/complete-upload",
            json={"mime_type": "image/jpeg", "storage_path": update_jpg},
            headers=headers,
        )
    ).status_code == 422
    assert (
        await client.post(
            f"{USER_PREFIX}/me/avatar/complete-upload",
            json={"mime_type": "image/svg+xml"},
            headers=headers,
        )
    ).status_code == 422

    # File staging chưa tồn tại -> 409
    assert (
        await client.post(
            f"{USER_PREFIX}/me/avatar/complete-upload",
            json={"mime_type": "image/jpeg"},
            headers=headers,
        )
    ).status_code == 409

    # File staging rỗng -> 422
    fake_storage.files.add(update_jpg)
    fake_storage.file_sizes[update_jpg] = 0
    assert (
        await client.post(
            f"{USER_PREFIX}/me/avatar/complete-upload",
            json={"mime_type": "image/jpeg"},
            headers=headers,
        )
    ).status_code == 422

    # File staging vượt dung lượng tối đa -> 413
    fake_storage.file_sizes[update_jpg] = AVATAR_MAX_SIZE_BYTES + 1
    assert (
        await client.post(
            f"{USER_PREFIX}/me/avatar/complete-upload",
            json={"mime_type": "image/jpeg"},
            headers=headers,
        )
    ).status_code == 413

    # Upload lần 1 (jpg) hợp lệ -> copy update.jpg -> current.jpg, xóa update.jpg, lưu current.jpg
    fake_storage.file_sizes[update_jpg] = 1024
    res_first = await client.post(
        f"{USER_PREFIX}/me/avatar/complete-upload",
        json={"mime_type": "image/jpeg"},
        headers=headers,
    )
    assert res_first.status_code == 200
    assert (
        res_first.json()["avatar_url"]
        == f"https://fake-storage.local/download/{current_jpg}"
        f"?exp={AVATAR_DOWNLOAD_URL_EXPIRES_IN}"
    )
    assert current_jpg in fake_storage.files
    assert update_jpg not in fake_storage.files
    assert (update_jpg, current_jpg) in fake_storage.copied_files

    user = await db_session.get(User, UUID(user_id))
    assert user.avatar_url == current_jpg

    # Đổi sang png -> copy update.png -> current.png, xóa current.jpg cũ và update.png
    fake_storage.files.add(update_png)
    fake_storage.file_sizes[update_png] = 2048
    res_second = await client.post(
        f"{USER_PREFIX}/me/avatar/complete-upload",
        json={"mime_type": "image/png"},
        headers=headers,
    )
    assert res_second.status_code == 200
    assert (
        res_second.json()["avatar_url"]
        == f"https://fake-storage.local/download/{current_png}"
        f"?exp={AVATAR_DOWNLOAD_URL_EXPIRES_IN}"
    )
    assert current_png in fake_storage.files
    assert current_jpg not in fake_storage.files
    assert update_png not in fake_storage.files

    await db_session.refresh(user)
    assert user.avatar_url == current_png

    # Upload lại cùng định dạng png -> không xóa current.png, chỉ xóa update.png
    fake_storage.files.add(update_png)
    fake_storage.file_sizes[update_png] = 4096
    fake_storage.deleted_keys.clear()
    res_same_ext = await client.post(
        f"{USER_PREFIX}/me/avatar/complete-upload",
        json={"mime_type": "image/png"},
        headers=headers,
    )
    assert res_same_ext.status_code == 200
    assert current_png in fake_storage.files
    assert update_png not in fake_storage.files
    assert fake_storage.deleted_keys == [update_png]


@pytest.mark.asyncio
async def test_avatar_complete_upload_ignores_cleanup_storage_error(
    client: AsyncClient, db_session: AsyncSession, fake_storage
):
    headers, user_id = await register_and_login(client, db_session, USER_1_DATA)
    update_jpg = f"avatars/{user_id}/update.jpg"
    current_jpg = f"avatars/{user_id}/current.jpg"

    fake_storage.files.add(update_jpg)
    fake_storage.file_sizes[update_jpg] = 1024
    fake_storage.fail_delete_keys = [update_jpg]

    res = await client.post(
        f"{USER_PREFIX}/me/avatar/complete-upload",
        json={"mime_type": "image/jpeg"},
        headers=headers,
    )
    assert res.status_code == 200
    assert current_jpg in fake_storage.files
    user = await db_session.get(User, UUID(user_id))
    assert user.avatar_url == current_jpg


@pytest.mark.asyncio
async def test_get_user_avatar_download_url(
    client: AsyncClient, db_session: AsyncSession, fake_storage
):
    headers, user_id = await register_and_login(client, db_session, USER_1_DATA)

    # User chưa có avatar -> 404
    assert (
        await client.get(f"{USER_PREFIX}/{user_id}/avatar/download-url")
    ).status_code == 404

    # User không tồn tại -> 404
    assert (
        await client.get(f"{USER_PREFIX}/{uuid4()}/avatar/download-url")
    ).status_code == 404

    # Avatar nội bộ (avatars/...) -> trả signed URL kèm expires_in
    update_jpg = f"avatars/{user_id}/update.jpg"
    current_jpg = f"avatars/{user_id}/current.jpg"
    fake_storage.files.add(update_jpg)
    fake_storage.file_sizes[update_jpg] = 1024
    assert (
        await client.post(
            f"{USER_PREFIX}/me/avatar/complete-upload",
            json={"mime_type": "image/jpeg"},
            headers=headers,
        )
    ).status_code == 200

    res_signed = await client.get(f"{USER_PREFIX}/{user_id}/avatar/download-url")
    assert res_signed.status_code == 200
    assert res_signed.json() == {
        "download_url": (
            f"https://fake-storage.local/download/{current_jpg}"
            f"?exp={AVATAR_DOWNLOAD_URL_EXPIRES_IN}"
        ),
        "expires_in": AVATAR_DOWNLOAD_URL_EXPIRES_IN,
    }

    # Avatar URL bên ngoài -> trả nguyên URL, expires_in = None
    user = await db_session.get(User, UUID(user_id))
    user.avatar_url = "https://cdn.example.com/avatar.jpg"
    await db_session.commit()

    res_external = await client.get(f"{USER_PREFIX}/{user_id}/avatar/download-url")
    assert res_external.status_code == 200
    assert res_external.json() == {
        "download_url": "https://cdn.example.com/avatar.jpg",
        "expires_in": None,
    }

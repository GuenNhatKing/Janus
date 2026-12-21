from uuid import UUID, uuid4

import pytest
from helpers import (
    ADMIN_PREFIX,
    create_video_id,
    make_user_data,
    register_and_login,
)
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import UserRole
from app.models.label import Label
from app.models.user import User
from app.models.video_label import VideoLabel

ADMIN_DATA = make_user_data("adminuser", "admin@example.com", "Admin User")
MOD_DATA = make_user_data("moduser", "mod@example.com", "Mod User")
USER_DATA = make_user_data("normaluser", "normal@example.com", "Normal User")


async def set_user_role(db_session: AsyncSession, user_id: str, role: UserRole) -> User:
    user = await db_session.get(User, UUID(user_id))
    user.role = role
    await db_session.commit()
    return user


@pytest.mark.asyncio
async def test_admin_labels_auth_and_permissions(
    client: AsyncClient, db_session: AsyncSession
):
    user_headers, _ = await register_and_login(client, db_session, USER_DATA)
    mod_headers, mod_id = await register_and_login(client, db_session, MOD_DATA)
    await set_user_role(db_session, mod_id, UserRole.MODERATOR)

    payload = {"name": "Music", "slug": "music", "description": "Music videos"}
    fake_id = uuid4()

    # Chưa đăng nhập -> 401
    assert (
        await client.post(f"{ADMIN_PREFIX}/labels", json=payload)
    ).status_code == 401
    assert (
        await client.patch(f"{ADMIN_PREFIX}/labels/{fake_id}", json={"name": "New"})
    ).status_code == 401
    assert (await client.delete(f"{ADMIN_PREFIX}/labels/{fake_id}")).status_code == 401

    # USER và MODERATOR không có quyền admin -> 403
    for headers in (user_headers, mod_headers):
        assert (
            await client.post(f"{ADMIN_PREFIX}/labels", json=payload, headers=headers)
        ).status_code == 403
        assert (
            await client.patch(
                f"{ADMIN_PREFIX}/labels/{fake_id}",
                json={"name": "New"},
                headers=headers,
            )
        ).status_code == 403
        assert (
            await client.delete(f"{ADMIN_PREFIX}/labels/{fake_id}", headers=headers)
        ).status_code == 403


@pytest.mark.asyncio
async def test_create_admin_label(client: AsyncClient, db_session: AsyncSession):
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)

    # Tạo nhãn thành công (có strip whitespace) -> 201
    res_ok = await client.post(
        f"{ADMIN_PREFIX}/labels",
        json={
            "name": "  Music  ",
            "slug": "  music  ",
            "description": "Music videos",
        },
        headers=admin_headers,
    )
    assert res_ok.status_code == 201
    body = res_ok.json()
    assert body["name"] == "Music"
    assert body["slug"] == "music"
    assert body["description"] == "Music videos"

    # Trùng name hoặc trùng slug -> 409
    assert (
        await client.post(
            f"{ADMIN_PREFIX}/labels",
            json={"name": "Music", "slug": "music-2"},
            headers=admin_headers,
        )
    ).status_code == 409
    assert (
        await client.post(
            f"{ADMIN_PREFIX}/labels",
            json={"name": "Music 2", "slug": "music"},
            headers=admin_headers,
        )
    ).status_code == 409

    # Validation lỗi: name/slug chỉ có khoảng trắng hoặc field thừa -> 422
    assert (
        await client.post(
            f"{ADMIN_PREFIX}/labels",
            json={"name": "   ", "slug": "valid-slug"},
            headers=admin_headers,
        )
    ).status_code == 422
    assert (
        await client.post(
            f"{ADMIN_PREFIX}/labels",
            json={"name": "Valid", "slug": "   "},
            headers=admin_headers,
        )
    ).status_code == 422
    assert (
        await client.post(
            f"{ADMIN_PREFIX}/labels",
            json={"name": "Valid", "slug": "valid", "extra": True},
            headers=admin_headers,
        )
    ).status_code == 422


@pytest.mark.asyncio
async def test_update_admin_label(client: AsyncClient, db_session: AsyncSession):
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)

    label_1 = (
        await client.post(
            f"{ADMIN_PREFIX}/labels",
            json={"name": "Music", "slug": "music", "description": "Old desc"},
            headers=admin_headers,
        )
    ).json()
    await client.post(
        f"{ADMIN_PREFIX}/labels",
        json={"name": "Gaming", "slug": "gaming"},
        headers=admin_headers,
    )

    label_1_id = label_1["id"]

    # Không tồn tại -> 404
    assert (
        await client.patch(
            f"{ADMIN_PREFIX}/labels/{uuid4()}",
            json={"name": "New Name"},
            headers=admin_headers,
        )
    ).status_code == 404

    # Payload rỗng -> 200, giữ nguyên dữ liệu
    res_empty = await client.patch(
        f"{ADMIN_PREFIX}/labels/{label_1_id}", json={}, headers=admin_headers
    )
    assert res_empty.status_code == 200
    assert res_empty.json()["name"] == "Music"

    # Trùng name hoặc slug với nhãn khác -> 409
    assert (
        await client.patch(
            f"{ADMIN_PREFIX}/labels/{label_1_id}",
            json={"name": "Gaming"},
            headers=admin_headers,
        )
    ).status_code == 409
    assert (
        await client.patch(
            f"{ADMIN_PREFIX}/labels/{label_1_id}",
            json={"slug": "gaming"},
            headers=admin_headers,
        )
    ).status_code == 409

    # Validation lỗi: name rỗng hoặc field thừa -> 422
    assert (
        await client.patch(
            f"{ADMIN_PREFIX}/labels/{label_1_id}",
            json={"name": "   "},
            headers=admin_headers,
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"{ADMIN_PREFIX}/labels/{label_1_id}",
            json={"extra": "x"},
            headers=admin_headers,
        )
    ).status_code == 422

    # Cập nhật hợp lệ (giữ nguyên slug cũ, đổi name & description) -> 200
    res_ok = await client.patch(
        f"{ADMIN_PREFIX}/labels/{label_1_id}",
        json={
            "name": "  Live Music  ",
            "slug": "music",
            "description": "Updated desc",
        },
        headers=admin_headers,
    )
    assert res_ok.status_code == 200
    body = res_ok.json()
    assert body["name"] == "Live Music"
    assert body["slug"] == "music"
    assert body["description"] == "Updated desc"


@pytest.mark.asyncio
async def test_delete_admin_label_and_cascade_video_labels(
    client: AsyncClient, db_session: AsyncSession
):
    admin_headers, admin_id = await register_and_login(client, db_session, ADMIN_DATA)
    await set_user_role(db_session, admin_id, UserRole.ADMIN)

    label_id = UUID(
        (
            await client.post(
                f"{ADMIN_PREFIX}/labels",
                json={"name": "Tech", "slug": "tech"},
                headers=admin_headers,
            )
        ).json()["id"]
    )

    video_id = await create_video_id(client, admin_headers, caption="Tech Video")
    db_session.add(VideoLabel(video_id=video_id, label_id=label_id))
    await db_session.commit()

    # Không tồn tại -> 404
    assert (
        await client.delete(f"{ADMIN_PREFIX}/labels/{uuid4()}", headers=admin_headers)
    ).status_code == 404

    # Xóa thành công -> 204, xóa cả Label và liên kết trong VideoLabel
    res_del = await client.delete(
        f"{ADMIN_PREFIX}/labels/{label_id}", headers=admin_headers
    )
    assert res_del.status_code == 204

    assert await db_session.get(Label, label_id) is None
    links = (
        (
            await db_session.execute(
                select(VideoLabel).where(VideoLabel.label_id == label_id)
            )
        )
        .scalars()
        .all()
    )
    assert links == []

    # Xóa lại lần nữa -> 404
    assert (
        await client.delete(f"{ADMIN_PREFIX}/labels/{label_id}", headers=admin_headers)
    ).status_code == 404

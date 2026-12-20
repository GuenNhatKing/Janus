import pytest
from httpx import AsyncClient

AUTH_PREFIX = "/api/v1/auth"

USER_DATA = {
    "email": "test@example.com",
    "username": "testuser",
    "display_name": "Test User",
    "password": "Password123!",
}


async def register_user(client: AsyncClient, data: dict = USER_DATA):
    return await client.post(f"{AUTH_PREFIX}/register", json=data)


async def login_user(client: AsyncClient, username: str, password: str):
    return await client.post(
        f"{AUTH_PREFIX}/login",
        data={"username": username, "password": password},
    )


@pytest.mark.asyncio
async def test_register_success(client: AsyncClient):
    res = await register_user(client)
    assert res.status_code == 201
    body = res.json()
    assert body["email"] == USER_DATA["email"]
    assert body["username"] == USER_DATA["username"]
    assert "password_hash" not in body


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "duplicate_field,new_value",
    [
        ("email", "otheruser"),
        ("username", "other@example.com"),
    ],
)
async def test_register_duplicate(
    client: AsyncClient, duplicate_field: str, new_value: str
):
    await register_user(client)

    dup_data = USER_DATA.copy()
    if duplicate_field == "email":
        dup_data["username"] = new_value
    else:
        dup_data["email"] = new_value

    res = await register_user(client, dup_data)
    assert res.status_code == 409


@pytest.mark.asyncio
async def test_login_success_and_fail(client: AsyncClient):
    await register_user(client)

    # Thành công bằng username
    res = await login_user(client, USER_DATA["username"], USER_DATA["password"])
    assert res.status_code == 200
    assert "access_token" in res.json()
    assert "refresh_token" in res.json()

    # Thất bại khi sai mật khẩu
    res_bad = await login_user(client, USER_DATA["username"], "WrongPass123!")
    assert res_bad.status_code == 401


@pytest.mark.asyncio
async def test_logout_revokes_access_token(client: AsyncClient):
    await register_user(client)
    tokens = (
        await login_user(client, USER_DATA["username"], USER_DATA["password"])
    ).json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    res = await client.post(f"{AUTH_PREFIX}/logout", headers=headers)
    assert res.status_code == 200

    # Dùng lại token cũ sau khi logout -> 401
    res_again = await client.post(f"{AUTH_PREFIX}/logout", headers=headers)
    assert res_again.status_code == 401


@pytest.mark.asyncio
async def test_refresh_rotation_and_reuse_detection(client: AsyncClient):
    await register_user(client)
    tokens = (
        await login_user(client, USER_DATA["username"], USER_DATA["password"])
    ).json()
    old_refresh = tokens["refresh_token"]

    # 1. Rotation bình thường
    res = await client.post(
        f"{AUTH_PREFIX}/refresh", json={"refresh_token": old_refresh}
    )
    assert res.status_code == 200
    new_refresh = res.json()["refresh_token"]
    assert new_refresh != old_refresh

    # 2. Reuse attack: dùng lại refresh token cũ -> 401 & family bị COMPROMISED
    res_reuse = await client.post(
        f"{AUTH_PREFIX}/refresh", json={"refresh_token": old_refresh}
    )
    assert res_reuse.status_code == 401

    # 3. Token mới trong cùng family cũng bị khóa -> 401
    res_new = await client.post(
        f"{AUTH_PREFIX}/refresh", json={"refresh_token": new_refresh}
    )
    assert res_new.status_code == 401


@pytest.mark.asyncio
async def test_change_password_invalidates_old_tokens(client: AsyncClient):
    await register_user(client)
    tokens = (
        await login_user(client, USER_DATA["username"], USER_DATA["password"])
    ).json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    # Sai mật khẩu cũ -> 400
    res_bad = await client.post(
        f"{AUTH_PREFIX}/change-password",
        json={"old_password": "WrongPassword1!", "new_password": "NewPassword123!"},
        headers=headers,
    )
    assert res_bad.status_code == 400

    # Đổi mật khẩu thành công -> 200
    res_ok = await client.post(
        f"{AUTH_PREFIX}/change-password",
        json={"old_password": USER_DATA["password"], "new_password": "NewPassword123!"},
        headers=headers,
    )
    assert res_ok.status_code == 200

    # Token cũ không còn dùng được -> 401
    res_old_token = await client.post(f"{AUTH_PREFIX}/logout", headers=headers)
    assert res_old_token.status_code == 401

    # Đăng nhập bằng mật khẩu mới -> 200
    res_new_login = await login_user(client, USER_DATA["username"], "NewPassword123!")
    assert res_new_login.status_code == 200

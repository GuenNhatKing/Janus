from uuid import UUID

from httpx import AsyncClient, Response

from app.core.enums import VideoVisibility

AUTH_PREFIX = "/api/v1/auth"
USER_PREFIX = "/api/v1/users"
VIDEO_PREFIX = "/api/v1/videos"
COMMENT_PREFIX = "/api/v1/comments"
LABEL_PREFIX = "/api/v1/labels"
ADMIN_PREFIX = "/api/v1/admin"

DEFAULT_PASSWORD = "Password123!"


def make_user_data(
    username: str = "testuser",
    email: str | None = None,
    display_name: str = "Test User",
    password: str = DEFAULT_PASSWORD,
) -> dict[str, str]:
    return {
        "email": email or f"{username}@example.com",
        "username": username,
        "display_name": display_name,
        "password": password,
    }


def make_video_payload(**overrides) -> dict:
    payload = {
        "mime_type": "video/mp4",
        "size_bytes": 1024 * 1024,
        "caption": "Video test",
        "description": "Mo ta video test",
        "visibility": VideoVisibility.PUBLIC.value,
        "allow_comments": True,
    }
    payload.update(overrides)
    return payload


async def register_user(client: AsyncClient, data: dict) -> Response:
    return await client.post(f"{AUTH_PREFIX}/register", json=data)


async def login_user(
    client: AsyncClient, username: str, password: str = DEFAULT_PASSWORD
) -> Response:
    return await client.post(
        f"{AUTH_PREFIX}/login",
        data={"username": username, "password": password},
    )


async def register_and_login(
    client: AsyncClient, user_data: dict | None = None
) -> tuple[dict[str, str], str]:
    data = user_data or make_user_data()
    reg_res = await register_user(client, data)
    assert reg_res.status_code == 201
    user_id = reg_res.json()["id"]

    login_res = await login_user(client, data["username"], data["password"])
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, user_id


async def create_video(
    client: AsyncClient,
    headers: dict[str, str],
    payload: dict | None = None,
) -> Response:
    return await client.post(
        f"{VIDEO_PREFIX}/",
        json=payload if payload is not None else make_video_payload(),
        headers=headers,
    )


async def create_video_id(
    client: AsyncClient,
    headers: dict[str, str],
    **payload_overrides,
) -> UUID:
    res = await create_video(client, headers, make_video_payload(**payload_overrides))
    assert res.status_code == 201
    return UUID(res.json()["video_id"])

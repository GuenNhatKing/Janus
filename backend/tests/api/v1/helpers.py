from datetime import datetime, timezone
from uuid import UUID

from httpx import AsyncClient, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import EMAIL_VERIFICATION_OTP_TASK
from app.core.enums import UserRole, VideoStatus, VideoVisibility
from app.models.outbox_event import OutboxEvent
from app.models.user import User
from app.models.video import Video

AUTH_PREFIX = "/api/v1/auth"
USER_PREFIX = "/api/v1/users"
VIDEO_PREFIX = "/api/v1/videos"
COMMENT_PREFIX = "/api/v1/comments"
LABEL_PREFIX = "/api/v1/labels"
ADMIN_PREFIX = "/api/v1/admin"
ADMIN_JOB_PREFIX = "/api/v1/admin/jobs"
MOD_VIDEO_PREFIX = "/api/v1/mod/videos"
MOD_COMMENT_PREFIX = "/api/v1/mod/comments"
MOD_REPORT_PREFIX = "/api/v1/mod/reports"
MOD_APPEAL_PREFIX = "/api/v1/mod/appeals"
MOD_USER_PREFIX = "/api/v1/mod/users"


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
        "caption": "Video test",
        "description": "Mo ta video test",
        "visibility": VideoVisibility.PUBLIC.value,
        "allow_comments": True,
    }
    payload.update(overrides)
    return payload


async def register_user(client: AsyncClient, data: dict) -> Response:
    return await client.post(f"{AUTH_PREFIX}/register", json=data)


async def confirm_email_verification(
    client: AsyncClient, email: str, otp: str
) -> Response:
    return await client.post(
        f"{AUTH_PREFIX}/email-verification/confirm",
        json={"email": email, "otp": otp},
    )


async def get_latest_otp_from_outbox(db_session: AsyncSession, email: str) -> str:
    events = (
        (
            await db_session.execute(
                select(OutboxEvent)
                .where(OutboxEvent.task_name == EMAIL_VERIFICATION_OTP_TASK)
            )
        )
        .scalars()
        .all()
    )
    matching_events = [
        event
        for event in events
        if event.payload and event.payload.get("recipient") == email
    ]
    if not matching_events:
        raise AssertionError(f"No OTP outbox event found for {email}")
    latest_event = max(
        matching_events,
        key=lambda event: (
            event.created_at,
            str(event.payload.get("expires_at", "")),
        ),
    )
    return str(latest_event.payload["otp"])


async def register_and_verify(
    client: AsyncClient, db_session: AsyncSession, data: dict
) -> Response:
    reg_res = await register_user(client, data)
    assert reg_res.status_code == 201

    otp = await get_latest_otp_from_outbox(db_session, data["email"])
    verify_res = await confirm_email_verification(client, data["email"], otp)
    assert verify_res.status_code == 200
    return reg_res


async def login_user(
    client: AsyncClient, username: str, password: str = DEFAULT_PASSWORD
) -> Response:
    return await client.post(
        f"{AUTH_PREFIX}/login",
        data={"username": username, "password": password},
    )


async def register_and_login(
    client: AsyncClient,
    db_session: AsyncSession,
    user_data: dict | None = None,
) -> tuple[dict[str, str], str]:
    data = user_data or make_user_data()
    reg_res = await register_and_verify(client, db_session, data)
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


async def set_user_role(
    db_session: AsyncSession,
    user_id: str | UUID,
    role: UserRole,
) -> User:
    target_id = UUID(user_id) if isinstance(user_id, str) else user_id
    user = await db_session.get(User, target_id)
    assert user is not None
    user.role = role
    await db_session.commit()
    return user


async def set_video_status(
    db_session: AsyncSession,
    video_id: UUID,
    status: VideoStatus,
) -> Video:
    video = await db_session.get(Video, video_id)
    assert video is not None
    video.status = status
    if status == VideoStatus.PUBLISHED:
        video.published_at = datetime.now(timezone.utc)
    await db_session.commit()
    return video


async def publish_video(db_session: AsyncSession, video_id: UUID) -> Video:
    return await set_video_status(db_session, video_id, VideoStatus.PUBLISHED)

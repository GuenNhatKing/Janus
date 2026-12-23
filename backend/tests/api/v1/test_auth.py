from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from helpers import (
    AUTH_PREFIX,
    confirm_email_verification,
    get_latest_otp_from_outbox,
    login_user,
    make_user_data,
    register_and_verify,
    register_user,
)
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    EMAIL_OTP_MAX_ATTEMPTS,
    EMAIL_OTP_RESEND_COOLDOWN_SECONDS,
    EMAIL_VERIFICATION_OTP_TASK,
)
from app.core.enums import OutboxEventStatus
from app.models.email_verification_otp import EmailVerificationOTP
from app.models.outbox_event import OutboxEvent

USER_DATA = make_user_data()


@pytest.mark.asyncio
async def test_register_and_email_verification_flow(
    client: AsyncClient, db_session: AsyncSession
):
    res = await register_user(client, USER_DATA)
    assert res.status_code == 201
    body = res.json()
    assert body["email"] == USER_DATA["email"]
    assert body["username"] == USER_DATA["username"]
    assert body["is_email_verified"] is False
    assert "password_hash" not in body

    # Kiểm tra đã ghi OutboxEvent ở trạng thái PENDING
    events = (await db_session.execute(select(OutboxEvent))).scalars().all()
    assert len(events) == 1
    assert events[0].task_name == EMAIL_VERIFICATION_OTP_TASK
    assert events[0].status == OutboxEventStatus.PENDING
    assert events[0].payload["recipient"] == USER_DATA["email"]

    # Chưa xác thực email -> đăng nhập bị 403
    res_unverified = await login_user(
        client, USER_DATA["username"], USER_DATA["password"]
    )
    assert res_unverified.status_code == 403

    # OTP sai định dạng -> 422
    assert (
        await confirm_email_verification(client, USER_DATA["email"], "123")
    ).status_code == 422

    # OTP sai giá trị -> 400
    otp = await get_latest_otp_from_outbox(db_session, USER_DATA["email"])
    wrong_otp = "000000" if otp != "000000" else "111111"
    assert (
        await confirm_email_verification(client, USER_DATA["email"], wrong_otp)
    ).status_code == 400

    # OTP đúng -> 200
    res_ok = await confirm_email_verification(client, USER_DATA["email"], otp)
    assert res_ok.status_code == 200

    # Xác thực lại khi đã verified -> 400
    assert (
        await confirm_email_verification(client, USER_DATA["email"], otp)
    ).status_code == 400

    # Sau khi xác thực -> đăng nhập thành công 200
    res_login = await login_user(client, USER_DATA["username"], USER_DATA["password"])
    assert res_login.status_code == 200
    assert "access_token" in res_login.json()


@pytest.mark.asyncio
async def test_email_verification_resend_cooldown_and_invalid(
    client: AsyncClient, db_session: AsyncSession
):
    reg_res = await register_user(client, USER_DATA)
    assert reg_res.status_code == 201
    user_id = UUID(reg_res.json()["id"])

    # Yêu cầu gửi lại ngay lập tức -> 429 kèm Retry-After
    res_cooldown = await client.post(
        f"{AUTH_PREFIX}/email-verification/request",
        json={"email": USER_DATA["email"]},
    )
    assert res_cooldown.status_code == 429
    assert "retry-after" in res_cooldown.headers

    # Lùi sent_at quá thời gian cooldown -> gửi lại thành công 200 & tạo thêm OutboxEvent
    otp_record = await db_session.get(EmailVerificationOTP, user_id)
    otp_record.sent_at = datetime.now(timezone.utc) - timedelta(
        seconds=EMAIL_OTP_RESEND_COOLDOWN_SECONDS + 5
    )
    await db_session.commit()

    res_resend = await client.post(
        f"{AUTH_PREFIX}/email-verification/request",
        json={"email": USER_DATA["email"]},
    )
    assert res_resend.status_code == 200
    events = (await db_session.execute(select(OutboxEvent))).scalars().all()
    assert len(events) == 2

    # Email không tồn tại -> 400
    assert (
        await client.post(
            f"{AUTH_PREFIX}/email-verification/request",
            json={"email": "unknown@example.com"},
        )
    ).status_code == 400

    # Xác thực bằng OTP mới -> 200, sau đó yêu cầu gửi lại -> 400
    new_otp = await get_latest_otp_from_outbox(db_session, USER_DATA["email"])
    assert (
        await confirm_email_verification(client, USER_DATA["email"], new_otp)
    ).status_code == 200
    assert (
        await client.post(
            f"{AUTH_PREFIX}/email-verification/request",
            json={"email": USER_DATA["email"]},
        )
    ).status_code == 400


@pytest.mark.asyncio
async def test_email_verification_otp_expired_and_max_attempts(
    client: AsyncClient, db_session: AsyncSession
):
    reg_res = await register_user(client, USER_DATA)
    user_id = UUID(reg_res.json()["id"])
    otp = await get_latest_otp_from_outbox(db_session, USER_DATA["email"])
    wrong_otp = "000000" if otp != "000000" else "111111"

    # Nhập sai quá số lần cho phép -> lần cuối trả 429
    for _ in range(EMAIL_OTP_MAX_ATTEMPTS - 1):
        assert (
            await confirm_email_verification(client, USER_DATA["email"], wrong_otp)
        ).status_code == 400
    assert (
        await confirm_email_verification(client, USER_DATA["email"], wrong_otp)
    ).status_code == 429

    # Kể cả nhập đúng OTP sau khi đã vượt quá số lần -> vẫn 429
    assert (
        await confirm_email_verification(client, USER_DATA["email"], otp)
    ).status_code == 429

    # OTP hết hạn -> 400 và bị xóa khỏi DB
    otp_record = await db_session.get(EmailVerificationOTP, user_id)
    otp_record.failed_attempts = 0
    otp_record.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    await db_session.commit()

    assert (
        await confirm_email_verification(client, USER_DATA["email"], otp)
    ).status_code == 400
    assert await db_session.get(EmailVerificationOTP, user_id) is None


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
    await register_user(client, USER_DATA)

    dup_data = USER_DATA.copy()
    if duplicate_field == "email":
        dup_data["username"] = new_value
    else:
        dup_data["email"] = new_value

    res = await register_user(client, dup_data)
    assert res.status_code == 409


@pytest.mark.asyncio
async def test_login_success_and_fail(client: AsyncClient, db_session: AsyncSession):
    await register_and_verify(client, db_session, USER_DATA)

    # Thành công bằng username
    res = await login_user(client, USER_DATA["username"], USER_DATA["password"])
    assert res.status_code == 200
    assert "access_token" in res.json()
    assert "refresh_token" in res.json()

    # Thất bại khi sai mật khẩu
    res_bad = await login_user(client, USER_DATA["username"], "WrongPass123!")
    assert res_bad.status_code == 401


@pytest.mark.asyncio
async def test_logout_revokes_access_token(
    client: AsyncClient, db_session: AsyncSession
):
    await register_and_verify(client, db_session, USER_DATA)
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
async def test_refresh_rotation_and_reuse_detection(
    client: AsyncClient, db_session: AsyncSession
):
    await register_and_verify(client, db_session, USER_DATA)
    tokens = (
        await login_user(client, USER_DATA["username"], USER_DATA["password"])
    ).json()
    old_refresh = tokens["refresh_token"]

    # Rotation bình thường
    res = await client.post(
        f"{AUTH_PREFIX}/refresh", json={"refresh_token": old_refresh}
    )
    assert res.status_code == 200
    new_refresh = res.json()["refresh_token"]
    assert new_refresh != old_refresh

    # Reuse attack: dùng lại refresh token cũ -> 401 & family bị COMPROMISED
    res_reuse = await client.post(
        f"{AUTH_PREFIX}/refresh", json={"refresh_token": old_refresh}
    )
    assert res_reuse.status_code == 401

    # Token mới trong cùng family cũng bị khóa -> 401
    res_new = await client.post(
        f"{AUTH_PREFIX}/refresh", json={"refresh_token": new_refresh}
    )
    assert res_new.status_code == 401


@pytest.mark.asyncio
async def test_change_password_invalidates_old_tokens(
    client: AsyncClient, db_session: AsyncSession
):
    await register_and_verify(client, db_session, USER_DATA)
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


@pytest.mark.asyncio
async def test_login_with_email_and_inactive_or_deleted_user(
    client: AsyncClient, db_session: AsyncSession
):
    reg_res = await register_and_verify(client, db_session, USER_DATA)
    user_id = UUID(reg_res.json()["id"])

    # Đăng nhập bằng email (chữ hoa + khoảng trắng) -> 200
    res_email = await login_user(
        client, f"  {USER_DATA['email'].upper()}  ", USER_DATA["password"]
    )
    assert res_email.status_code == 200
    body = res_email.json()
    assert body["token_type"] == "bearer"
    assert "access_token" in body
    assert "refresh_token" in body

    # Tài khoản bị khóa (is_active=False) -> 401
    from app.models.user import User

    user = await db_session.get(User, user_id)
    user.is_active = False
    await db_session.commit()
    assert (
        await login_user(client, USER_DATA["username"], USER_DATA["password"])
    ).status_code == 401

    # Tài khoản đã soft-delete -> 401
    user.is_active = True
    user.deleted_at = datetime.now(timezone.utc)
    await db_session.commit()
    assert (
        await login_user(client, USER_DATA["username"], USER_DATA["password"])
    ).status_code == 401


@pytest.mark.asyncio
async def test_register_and_change_password_validation_errors(
    client: AsyncClient, db_session: AsyncSession
):
    # Mật khẩu quá ngắn / email sai định dạng -> 422
    bad_register = {**USER_DATA, "email": "not-an-email"}
    assert (await register_user(client, bad_register)).status_code == 422

    bad_password = {**USER_DATA, "password": "123"}
    assert (await register_user(client, bad_password)).status_code == 422

    await register_and_verify(client, db_session, USER_DATA)
    tokens = (
        await login_user(client, USER_DATA["username"], USER_DATA["password"])
    ).json()
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    # Thiếu field / mật khẩu mới quá ngắn -> 422
    assert (
        await client.post(
            f"{AUTH_PREFIX}/change-password",
            json={"old_password": USER_DATA["password"], "new_password": "123"},
            headers=headers,
        )
    ).status_code == 422

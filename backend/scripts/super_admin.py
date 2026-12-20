import asyncio
from getpass import getpass
from uuid import UUID

import httpx
from sqlalchemy import select

from app.core.db_session import AsyncSessionLocal
from app.core.enums import UserRole
from app.models.user import User

DEFAULT_API_URL = "http://127.0.0.1:8000"
REGISTER_PATH = "/api/v1/auth/register"
VERIFY_EMAIL_PATH = "/api/v1/auth/email-verification/confirm"


async def has_super_admin() -> bool:
    async with AsyncSessionLocal() as db:
        return (
            await db.scalar(
                select(User.id).where(User.role == UserRole.SUPER_ADMIN).limit(1)
            )
            is not None
        )


async def create_super_admin() -> None:
    if await has_super_admin():
        print("Hệ thống đã có SUPER_ADMIN. Không tạo thêm tài khoản.")
        return

    print("Nhập thông tin tài khoản SUPER_ADMIN:")
    email = input("Email: ").strip()
    username = input("Username: ").strip()
    display_name = input("Display name: ").strip()
    password = getpass("Password: ")
    password_confirmation = getpass("Confirm password: ")

    if password != password_confirmation:
        print("Mật khẩu xác nhận không khớp.")
        return

    api_url = input(f"API base URL [{DEFAULT_API_URL}]: ").strip()
    api_url = api_url or DEFAULT_API_URL
    api_url = api_url.rstrip("/")

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{api_url}{REGISTER_PATH}",
                json={
                    "email": email,
                    "username": username,
                    "display_name": display_name,
                    "password": password,
                },
            )
            response.raise_for_status()
            registered_user = response.json()

            registered_user_id = registered_user.get("id")
            if registered_user_id is None:
                raise ValueError("API đăng ký không trả về id tài khoản.")

            user_id = UUID(registered_user_id)

            otp = input("Nhập mã OTP đã được gửi đến email: ").strip()
            verification_response = await client.post(
                f"{api_url}{VERIFY_EMAIL_PATH}",
                json={
                    "email": email,
                    "otp": otp,
                },
            )
            verification_response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        print(
            f"Đăng ký hoặc xác thực email thất bại "
            f"({exc.response.status_code}): {exc.response.text}"
        )
        return
    except (httpx.HTTPError, ValueError) as exc:
        print(f"Không thể tạo SUPER_ADMIN: {exc}")
        return

    async with AsyncSessionLocal() as db:
        user = await db.scalar(select(User).where(User.id == user_id))
        if (
            user is None
            or user.role != UserRole.USER
            or not user.is_email_verified
        ):
            await db.rollback()
            print(
                "Không thể nâng quyền: tài khoản không tồn tại, "
                "không còn là USER hoặc email chưa được xác thực."
            )
            return

        user.role = UserRole.SUPER_ADMIN
        created_email = user.email
        await db.commit()

    print(f"Đã tạo SUPER_ADMIN thành công: {created_email}")


if __name__ == "__main__":
    asyncio.run(create_super_admin())

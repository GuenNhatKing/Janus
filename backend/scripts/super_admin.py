import asyncio
from getpass import getpass
from uuid import UUID

import httpx
from sqlalchemy import select, text

from app.core.db_session import AsyncSessionLocal
from app.core.enums import UserRole
from app.models.user import User

DEFAULT_API_URL = "http://127.0.0.1:8000"
REGISTER_PATH = "/api/v1/auth/register"
SUPER_ADMIN_LOCK_ID = 834729105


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

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{api_url.rstrip('/')}{REGISTER_PATH}",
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
        async with AsyncSessionLocal() as db:
            await db.execute(
                text("SELECT pg_advisory_xact_lock(:lock_id)"),
                {"lock_id": SUPER_ADMIN_LOCK_ID},
            )

            existing_super_admin_id = await db.scalar(
                select(User.id).where(User.role == UserRole.SUPER_ADMIN).limit(1)
            )
            if existing_super_admin_id is not None:
                await db.rollback()
                print(
                    "Một SUPER_ADMIN khác đã được tạo. "
                    "Tài khoản vừa đăng ký vẫn giữ role USER."
                )
                return

            user = await db.scalar(
                select(User).where(User.id == user_id).with_for_update()
            )
            if user is None or user.role != UserRole.USER:
                await db.rollback()
                print("Không thể xác định tài khoản USER vừa đăng ký để nâng quyền.")
                return

            user.role = UserRole.SUPER_ADMIN
            created_email = user.email
            await db.commit()
    except httpx.HTTPStatusError as exc:
        print(f"Đăng ký thất bại ({exc.response.status_code}): {exc.response.text}")
        return
    except (httpx.HTTPError, ValueError) as exc:
        print(f"Không thể tạo SUPER_ADMIN: {exc}")
        return

    print(f"Đã tạo SUPER_ADMIN thành công: {created_email}")


if __name__ == "__main__":
    asyncio.run(create_super_admin())

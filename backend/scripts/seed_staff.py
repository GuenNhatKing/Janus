import argparse
import asyncio
from dataclasses import dataclass

from pydantic import TypeAdapter
from sqlalchemy import or_, select

from app.core.constants import DEFAULT_TOKEN_VERSION
from app.core.db_session import AsyncSessionLocal
from app.core.enums import UserRole
from app.core.security import hash_password
from app.core.validator import (
    ValidDisplayName,
    ValidEmail,
    ValidPassword,
    ValidUsername,
)
from app.models.user import User

DEFAULT_ADMINS = 2
DEFAULT_MODERATORS = 3
DEFAULT_EMAIL_DOMAIN = "guennhatking.me"
DEFAULT_PASSWORD = "JanusStaff123!"

EMAIL_ADAPTER = TypeAdapter(ValidEmail)
USERNAME_ADAPTER = TypeAdapter(ValidUsername)
DISPLAY_NAME_ADAPTER = TypeAdapter(ValidDisplayName)
PASSWORD_ADAPTER = TypeAdapter(ValidPassword)

NUMBER_WORDS = (
    "Khong",
    "Mot",
    "Hai",
    "Ba",
    "Bon",
    "Nam",
    "Sau",
    "Bay",
    "Tam",
    "Chin",
)


@dataclass(frozen=True)
class StaffSpec:
    role: UserRole
    username: str
    email: str
    display_name: str


def index_to_words(index: int) -> str:
    return " ".join(NUMBER_WORDS[int(ch)] for ch in str(index))


def build_staff_specs(
    admins: int,
    moderators: int,
    email_domain: str,
) -> list[StaffSpec]:
    domain = email_domain.strip().lstrip("@").lower()
    specs: list[StaffSpec] = []

    for i in range(1, admins + 1):
        raw_username = f"admin{i}"
        specs.append(
            StaffSpec(
                role=UserRole.ADMIN,
                username=USERNAME_ADAPTER.validate_python(raw_username),
                email=EMAIL_ADAPTER.validate_python(f"{raw_username}@{domain}"),
                display_name=DISPLAY_NAME_ADAPTER.validate_python(
                    f"Admin {index_to_words(i)}"
                ),
            )
        )

    for i in range(1, moderators + 1):
        raw_username = f"moderator{i}"
        specs.append(
            StaffSpec(
                role=UserRole.MODERATOR,
                username=USERNAME_ADAPTER.validate_python(raw_username),
                email=EMAIL_ADAPTER.validate_python(f"{raw_username}@{domain}"),
                display_name=DISPLAY_NAME_ADAPTER.validate_python(
                    f"Moderator {index_to_words(i)}"
                ),
            )
        )

    return specs


async def seed_staff(
    admins: int,
    moderators: int,
    email_domain: str,
    password: str,
    dry_run: bool,
) -> None:
    validated_password = PASSWORD_ADAPTER.validate_python(password)
    specs = build_staff_specs(
        admins=admins,
        moderators=moderators,
        email_domain=email_domain,
    )

    if not specs:
        print("Không có tài khoản nào cần tạo.")
        return

    if dry_run:
        print("[DRY-RUN] Danh sách tài khoản sẽ tạo/cập nhật:")
        print(f"{'ROLE':<12} {'USERNAME':<16} {'EMAIL':<34} {'DISPLAY NAME'}")
        print("-" * 82)
        for spec in specs:
            print(
                f"{spec.role.value:<12} {spec.username:<16} "
                f"{spec.email:<34} {spec.display_name}"
            )
        return

    password_hash = hash_password(validated_password)
    results: list[tuple[StaffSpec, str]] = []

    async with AsyncSessionLocal() as db:
        for spec in specs:
            existing = await db.scalar(
                select(User).where(
                    or_(User.username == spec.username, User.email == spec.email)
                )
            )
            if existing is None:
                user = User(
                    email=spec.email,
                    username=spec.username,
                    display_name=spec.display_name,
                    password_hash=password_hash,
                    role=spec.role,
                    is_active=True,
                    is_email_verified=True,
                    token_version=DEFAULT_TOKEN_VERSION,
                )
                db.add(user)
                await db.flush()
                results.append((spec, "created"))
                continue

            if existing.role == UserRole.SUPER_ADMIN:
                results.append((spec, "skipped_super_admin"))
                continue

            changed = False
            if not existing.is_active:
                existing.is_active = True
                changed = True
            if not existing.is_email_verified:
                existing.is_email_verified = True
                changed = True
            if existing.deleted_at is not None:
                existing.deleted_at = None
                changed = True
            if existing.role != spec.role:
                existing.role = spec.role
                changed = True

            status = "reactivated" if changed else "existing"
            results.append((spec, status))

        await db.commit()

    print(f"{'ROLE':<12} {'USERNAME':<16} {'EMAIL':<34} {'PASSWORD':<18} {'STATUS'}")
    print("-" * 98)
    for spec, status in results:
        print(
            f"{spec.role.value:<12} {spec.username:<16} "
            f"{spec.email:<34} {validated_password:<18} {status}"
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Tạo tài khoản Admin phụ và Moderator (email ảo, tự active)."
    )
    parser.add_argument(
        "--admins",
        type=int,
        default=DEFAULT_ADMINS,
        help=f"Số lượng tài khoản ADMIN phụ (mặc định: {DEFAULT_ADMINS}).",
    )
    parser.add_argument(
        "--moderators",
        type=int,
        default=DEFAULT_MODERATORS,
        help=f"Số lượng tài khoản MODERATOR (mặc định: {DEFAULT_MODERATORS}).",
    )
    parser.add_argument(
        "--email-domain",
        default=DEFAULT_EMAIL_DOMAIN,
        help=f"Tên miền email ảo (mặc định: {DEFAULT_EMAIL_DOMAIN}).",
    )
    parser.add_argument(
        "--password",
        default=DEFAULT_PASSWORD,
        help="Mật khẩu chung cho các tài khoản quản trị.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Chỉ kiểm tra dữ liệu và in danh sách, không ghi vào DB.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.admins < 0 or args.moderators < 0:
        raise SystemExit("--admins và --moderators phải >= 0.")
    asyncio.run(
        seed_staff(
            admins=args.admins,
            moderators=args.moderators,
            email_domain=args.email_domain,
            password=args.password,
            dry_run=args.dry_run,
        )
    )


if __name__ == "__main__":
    main()

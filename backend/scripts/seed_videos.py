import argparse
import asyncio
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
from pydantic import TypeAdapter
from sqlalchemy import or_, select

from app.core.constants import (
    AVATAR_MAX_SIZE_BYTES,
    DEFAULT_TOKEN_VERSION,
    USERNAME_MAX_LENGTH,
    VIDEO_CAPTION_MAX_LENGTH,
)
from app.core.db_session import AsyncSessionLocal
from app.core.enums import UserRole, VideoStatus, VideoVisibility
from app.core.security import hash_password
from app.core.validator import (
    ValidDisplayName,
    ValidEmail,
    ValidPassword,
    ValidUsername,
)
from app.models.label import Label
from app.models.user import User
from app.models.video import Video

DEFAULT_API_URL = "http://127.0.0.1:8000"
DEFAULT_JSON_PATH = Path("scripts/tmp/videos_300_ratio.json")
DEFAULT_AVATARS_DIR = Path("scripts/tmp/avatars")
DEFAULT_EMAIL_DOMAIN = "guennhatking.me"
DEFAULT_PASSWORD = "JanusSeed123!"
DEFAULT_CONCURRENCY = 3

LOGIN_PATH = "/api/v1/auth/login"
AVATAR_UPLOAD_URL_PATH = "/api/v1/users/me/avatar/upload-url"
AVATAR_COMPLETE_UPLOAD_PATH = "/api/v1/users/me/avatar/complete-upload"
VIDEOS_PATH = "/api/v1/videos/"

EMAIL_ADAPTER = TypeAdapter(ValidEmail)
USERNAME_ADAPTER = TypeAdapter(ValidUsername)
DISPLAY_NAME_ADAPTER = TypeAdapter(ValidDisplayName)
PASSWORD_ADAPTER = TypeAdapter(ValidPassword)

LABEL_MAP: dict[str, tuple[str, str, str]] = {
    "congnghe": ("congnghe", "Công nghệ", "Video về công nghệ và thiết bị"),
    "dance": ("dance", "Nhảy múa", "Video nhảy múa và vũ đạo"),
    "dulich": ("dulich", "Du lịch", "Video khám phá và du lịch"),
    "gaming": ("gaming", "Gaming", "Video trò chơi điện tử"),
    "learnontiktok": ("hoctap", "Học tập", "Video học tập và kiến thức hữu ích"),
    "nauan": ("nauan", "Nấu ăn", "Video ẩm thực và công thức nấu ăn"),
    "thoitrang": ("thoitrang", "Thời trang", "Video phối đồ và xu hướng thời trang"),
}

IMAGE_EXT_BY_MIME: dict[str, str] = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}


@dataclass(frozen=True)
class AuthorSpec:
    source_username: str
    username: str
    email: str
    display_name: str
    avatar_url: str | None


@dataclass(frozen=True)
class AuthorRecord:
    id: UUID
    avatar_url: str | None


@dataclass(frozen=True)
class SeedStats:
    uploaded: int = 0
    skipped: int = 0
    failed: int = 0


def normalize_username(raw_username: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]", "", raw_username).lower()
    cleaned = cleaned[:USERNAME_MAX_LENGTH]
    return USERNAME_ADAPTER.validate_python(cleaned)


def normalize_display_name(raw_name: str) -> str:
    text = raw_name.replace("&", " và ")
    text = "".join(ch if ch.isalpha() or ch.isspace() else " " for ch in text)
    text = " ".join(text.split())
    if not text:
        text = "Nguoi Dung"
    return DISPLAY_NAME_ADAPTER.validate_python(text)


def detect_image_mime(data: bytes, content_type: str | None) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"

    if content_type:
        mime = content_type.split(";", 1)[0].strip().lower()
        if mime in IMAGE_EXT_BY_MIME:
            return mime
    return None


def find_existing_avatar_file(
    avatars_dir: Path,
    username: str,
) -> tuple[Path, str] | None:
    for mime_type, ext in IMAGE_EXT_BY_MIME.items():
        candidate = avatars_dir / f"{username}.{ext}"
        if (
            candidate.is_file()
            and 0 < candidate.stat().st_size <= AVATAR_MAX_SIZE_BYTES
        ):
            return candidate, mime_type
    return None


def build_label_spec(raw_label: str) -> tuple[str, str, str]:
    if raw_label in LABEL_MAP:
        return LABEL_MAP[raw_label]
    slug = raw_label.strip().lower()
    return slug, raw_label.strip().title(), f"Video chủ đề {raw_label.strip()}"


def build_author_specs(
    videos: list[dict[str, Any]],
    email_domain: str,
) -> dict[str, AuthorSpec]:
    domain = email_domain.strip().lstrip("@").lower()
    authors: dict[str, AuthorSpec] = {}
    used_usernames: set[str] = set()

    for video in videos:
        author = video.get("author") or {}
        source_username = str(author.get("username") or "").strip()
        if not source_username or source_username in authors:
            continue

        username = normalize_username(source_username)
        if username in used_usernames:
            raise ValueError(
                f"Trùng username sau chuẩn hóa: {source_username} -> {username}"
            )
        used_usernames.add(username)

        raw_nickname = str(author.get("nickname") or username)
        display_name = normalize_display_name(raw_nickname)
        email = EMAIL_ADAPTER.validate_python(f"{username}@{domain}")
        avatar_url = author.get("avatar") or None

        authors[source_username] = AuthorSpec(
            source_username=source_username,
            username=username,
            email=email,
            display_name=display_name,
            avatar_url=str(avatar_url) if avatar_url else None,
        )

    return authors


def build_description(video: dict[str, Any]) -> str | None:
    desc = str(video.get("desc") or "").strip()
    raw_hashtags = video.get("hashtags") or []
    hashtags = [
        f"#{str(tag).strip().lstrip('#')}" for tag in raw_hashtags if str(tag).strip()
    ]
    parts = [part for part in (desc, " ".join(hashtags)) if part]
    return "\n\n".join(parts) if parts else None


def build_caption(video: dict[str, Any]) -> str:
    raw_title = str(video.get("title") or video.get("id") or "Video").strip()
    return raw_title[:VIDEO_CAPTION_MAX_LENGTH]


def load_videos(json_path: Path) -> list[dict[str, Any]]:
    with json_path.open("r", encoding="utf-8") as file:
        data = json.load(file)
    if not isinstance(data, list):
        raise ValueError("File JSON phải chứa danh sách các video.")
    return data


async def ensure_labels(label_keys: list[str]) -> dict[str, UUID]:
    result: dict[str, UUID] = {}
    async with AsyncSessionLocal() as db:
        for raw_label in label_keys:
            slug, name, description = build_label_spec(raw_label)
            existing = await db.scalar(
                select(Label).where(or_(Label.slug == slug, Label.name == name))
            )
            if existing is None:
                existing = Label(name=name, slug=slug, description=description)
                db.add(existing)
                await db.flush()
                print(f"[LABEL] Tạo mới: {slug} ({name})")
            else:
                print(f"[LABEL] Đã tồn tại: {existing.slug} ({existing.name})")
            result[raw_label] = existing.id
        await db.commit()
    return result


async def ensure_authors(
    author_specs: dict[str, AuthorSpec],
    password: str,
) -> dict[str, AuthorRecord]:
    password_hash = hash_password(password)
    users_by_source: dict[str, AuthorRecord] = {}

    async with AsyncSessionLocal() as db:
        created_count = 0
        existing_count = 0
        orm_users: dict[str, User] = {}
        for source_username, spec in author_specs.items():
            user = await db.scalar(
                select(User).where(
                    or_(User.username == spec.username, User.email == spec.email)
                )
            )
            if user is None:
                user = User(
                    email=spec.email,
                    username=spec.username,
                    display_name=spec.display_name,
                    password_hash=password_hash,
                    role=UserRole.USER,
                    is_active=True,
                    is_email_verified=True,
                    token_version=DEFAULT_TOKEN_VERSION,
                )
                db.add(user)
                await db.flush()
                created_count += 1
            else:
                existing_count += 1
                if not user.is_active:
                    user.is_active = True
                if not user.is_email_verified:
                    user.is_email_verified = True
                if user.deleted_at is not None:
                    user.deleted_at = None
            orm_users[source_username] = user

        for source_username, user in orm_users.items():
            users_by_source[source_username] = AuthorRecord(
                id=user.id,
                avatar_url=user.avatar_url,
            )
        await db.commit()
        print(
            f"[USER] Tạo mới: {created_count}, đã tồn tại: {existing_count} "
            f"(tổng: {len(users_by_source)})"
        )
    return users_by_source


async def download_avatars(
    author_specs: dict[str, AuthorSpec],
    avatars_dir: Path,
    redownload: bool,
) -> dict[str, tuple[Path, str]]:
    avatars_dir.mkdir(parents=True, exist_ok=True)
    local_files: dict[str, tuple[Path, str]] = {}
    downloaded = 0
    reused = 0
    failed = 0

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(30.0, connect=10.0),
        follow_redirects=True,
    ) as client:
        for source_username, spec in author_specs.items():
            if not redownload:
                existing = find_existing_avatar_file(avatars_dir, spec.username)
                if existing is not None:
                    local_files[source_username] = existing
                    reused += 1
                    continue

            if not spec.avatar_url:
                continue

            try:
                response = await client.get(spec.avatar_url)
                response.raise_for_status()
                content = response.content
                if not content or len(content) > AVATAR_MAX_SIZE_BYTES:
                    raise ValueError(
                        f"Kích thước ảnh không hợp lệ: {len(content)} bytes"
                    )
                mime_type = detect_image_mime(
                    content, response.headers.get("content-type")
                )
                if mime_type is None:
                    raise ValueError("Định dạng ảnh không được hỗ trợ")

                ext = IMAGE_EXT_BY_MIME[mime_type]
                target_path = avatars_dir / f"{spec.username}.{ext}"
                target_path.write_bytes(content)
                local_files[source_username] = (target_path, mime_type)
                downloaded += 1
            except Exception as exc:
                failed += 1
                print(
                    f"[AVATAR WARN] Không tải được avatar cho {spec.username}: "
                    f"{type(exc).__name__}: {exc}"
                )

    print(
        f"[AVATAR DOWNLOAD] Tải mới: {downloaded}, tái sử dụng: {reused}, lỗi: {failed}"
    )
    return local_files


async def login_user(
    client: httpx.AsyncClient,
    api_url: str,
    username: str,
    password: str,
) -> str:
    response = await client.post(
        f"{api_url}{LOGIN_PATH}",
        data={"username": username, "password": password},
    )
    response.raise_for_status()
    token = response.json().get("access_token")
    if not token:
        raise ValueError(f"Login không trả access_token cho {username}")
    return str(token)


class TokenManager:
    def __init__(
        self,
        client: httpx.AsyncClient,
        api_url: str,
        password: str,
    ) -> None:
        self.client = client
        self.api_url = api_url
        self.password = password
        self._tokens: dict[str, str] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def get_headers(
        self,
        username: str,
        force_refresh: bool = False,
    ) -> dict[str, str]:
        lock = self._locks.setdefault(username, asyncio.Lock())
        async with lock:
            if force_refresh or username not in self._tokens:
                self._tokens[username] = await login_user(
                    client=self.client,
                    api_url=self.api_url,
                    username=username,
                    password=self.password,
                )
            return {"Authorization": f"Bearer {self._tokens[username]}"}


async def api_request_with_reauth(
    client: httpx.AsyncClient,
    token_manager: TokenManager,
    username: str,
    method: str,
    url: str,
    **kwargs: Any,
) -> httpx.Response:
    headers = await token_manager.get_headers(username)
    response = await client.request(method, url, headers=headers, **kwargs)
    if response.status_code == 401:
        headers = await token_manager.get_headers(username, force_refresh=True)
        response = await client.request(method, url, headers=headers, **kwargs)
    response.raise_for_status()
    return response


async def upload_avatars(
    api_client: httpx.AsyncClient,
    storage_client: httpx.AsyncClient,
    token_manager: TokenManager,
    api_url: str,
    author_specs: dict[str, AuthorSpec],
    users_by_source: dict[str, AuthorRecord],
    avatar_files: dict[str, tuple[Path, str]],
    refresh_avatars: bool,
) -> None:
    uploaded = 0
    skipped = 0
    failed = 0

    for source_username, spec in author_specs.items():
        user = users_by_source[source_username]
        if (
            not refresh_avatars
            and user.avatar_url is not None
            and user.avatar_url.startswith("avatars/")
        ):
            skipped += 1
            continue

        file_info = avatar_files.get(source_username)
        if file_info is None:
            skipped += 1
            continue

        avatar_path, mime_type = file_info
        try:
            init_res = await api_request_with_reauth(
                api_client,
                token_manager,
                spec.username,
                "POST",
                f"{api_url}{AVATAR_UPLOAD_URL_PATH}",
                json={"mime_type": mime_type},
            )
            upload_url = init_res.json()["upload_url"]

            avatar_bytes = avatar_path.read_bytes()
            put_res = await storage_client.put(
                upload_url,
                content=avatar_bytes,
                headers={"Content-Type": mime_type},
            )
            put_res.raise_for_status()

            await api_request_with_reauth(
                api_client,
                token_manager,
                spec.username,
                "POST",
                f"{api_url}{AVATAR_COMPLETE_UPLOAD_PATH}",
                json={"mime_type": mime_type},
            )
            uploaded += 1
        except Exception as exc:
            failed += 1
            print(f"[AVATAR WARN] Upload thất bại cho {spec.username}: {exc}")

    print(f"[AVATAR UPLOAD] Thành công: {uploaded}, bỏ qua: {skipped}, lỗi: {failed}")


async def load_existing_videos(
    owner_ids: list[UUID],
) -> tuple[set[tuple[UUID, str]], dict[tuple[UUID, str], UUID]]:
    if not owner_ids:
        return set(), {}
    async with AsyncSessionLocal() as db:
        rows = (
            await db.execute(
                select(Video.id, Video.owner_id, Video.caption, Video.status)
                .where(
                    Video.owner_id.in_(owner_ids),
                    Video.deleted_at.is_(None),
                    Video.status != VideoStatus.FAILED,
                )
                .order_by(Video.created_at.desc())
            )
        ).all()

    completed: set[tuple[UUID, str]] = set()
    uploading: dict[tuple[UUID, str], UUID] = {}
    for video_id, owner_id, caption, status in rows:
        key = (owner_id, caption or "")
        if status == VideoStatus.UPLOADING:
            uploading.setdefault(key, video_id)
        else:
            completed.add(key)
    return completed, uploading


async def upload_single_video(
    index: int,
    total: int,
    video: dict[str, Any],
    base_dir: Path,
    api_url: str,
    api_client: httpx.AsyncClient,
    storage_client: httpx.AsyncClient,
    token_manager: TokenManager,
    author_specs: dict[str, AuthorSpec],
    users_by_source: dict[str, AuthorRecord],
    label_ids_by_key: dict[str, UUID],
    existing_captions: set[tuple[UUID, str]],
    uploading_video_ids: dict[tuple[UUID, str], UUID],
    skip_existing: bool,
    semaphore: asyncio.Semaphore,
) -> str:
    source_username = str((video.get("author") or {}).get("username") or "").strip()
    spec = author_specs[source_username]
    owner = users_by_source[source_username]
    caption = build_caption(video)
    video_key = (owner.id, caption)

    if skip_existing and video_key in existing_captions:
        print(f"[{index}/{total}] SKIP (đã tồn tại): {spec.username} - {caption}")
        return "skipped"

    file_path = base_dir / str(video["filePath"])
    if not file_path.is_file():
        print(f"[{index}/{total}] FAIL (thiếu file): {file_path}")
        return "failed"

    raw_label = str(video.get("label") or "").strip()
    label_id = label_ids_by_key.get(raw_label)

    async with semaphore:
        try:
            existing_uploading_id = uploading_video_ids.get(video_key)
            if existing_uploading_id is not None:
                renew_res = await api_request_with_reauth(
                    api_client,
                    token_manager,
                    spec.username,
                    "POST",
                    f"{api_url}/api/v1/videos/{existing_uploading_id}/upload-url",
                )
                created = renew_res.json()
                action_label = "RESUME"
            else:
                create_payload = {
                    "mime_type": "video/mp4",
                    "caption": caption,
                    "description": build_description(video),
                    "visibility": VideoVisibility.PUBLIC.value,
                    "allow_comments": True,
                }
                create_res = await api_request_with_reauth(
                    api_client,
                    token_manager,
                    spec.username,
                    "POST",
                    f"{api_url}{VIDEOS_PATH}",
                    json=create_payload,
                )
                created_video_id = create_res.json()["video_id"]
                # URL trả về từ POST /videos bị ký sai content-type, nên lấy lại
                # URL qua endpoint renew (dùng mime_type đã lưu trong DB).
                renew_res = await api_request_with_reauth(
                    api_client,
                    token_manager,
                    spec.username,
                    "POST",
                    f"{api_url}/api/v1/videos/{created_video_id}/upload-url",
                )
                created = renew_res.json()
                action_label = "OK"
            video_id = created["video_id"]
            upload_url = created["upload_url"]

            file_bytes = await asyncio.to_thread(file_path.read_bytes)
            put_res = await storage_client.put(
                upload_url,
                content=file_bytes,
                headers={"Content-Type": "video/mp4"},
            )
            put_res.raise_for_status()

            if label_id is not None:
                await api_request_with_reauth(
                    api_client,
                    token_manager,
                    spec.username,
                    "PUT",
                    f"{api_url}/api/v1/videos/{video_id}/labels",
                    json={"label_ids": [str(label_id)]},
                )

            await api_request_with_reauth(
                api_client,
                token_manager,
                spec.username,
                "POST",
                f"{api_url}/api/v1/videos/{video_id}/complete-upload",
            )
            existing_captions.add(video_key)
            uploading_video_ids.pop(video_key, None)
            print(f"[{index}/{total}] {action_label}: {spec.username} - {caption}")
            return "uploaded"
        except Exception as exc:
            detail = ""
            if isinstance(exc, httpx.HTTPStatusError):
                detail = f" ({exc.response.status_code}: {exc.response.text})"
            print(
                f"[{index}/{total}] FAIL: {spec.username} - {caption}{detail} | "
                f"{type(exc).__name__}: {exc}"
            )
            return "failed"


async def run_seed(args: argparse.Namespace) -> None:
    password = PASSWORD_ADAPTER.validate_python(args.password)
    json_path = Path(args.json_path).resolve()
    base_dir = json_path.parent
    avatars_dir = Path(args.avatars_dir).resolve()
    api_url = args.api_url.rstrip("/")

    all_videos = load_videos(json_path)
    end = args.offset + args.limit if args.limit is not None else None
    selected_videos = all_videos[args.offset : end]

    label_keys = sorted(
        {str(v.get("label") or "").strip() for v in selected_videos if v.get("label")}
    )
    author_specs = build_author_specs(
        videos=selected_videos,
        email_domain=args.email_domain,
    )
    missing_files = [
        str(base_dir / str(v["filePath"]))
        for v in selected_videos
        if not (base_dir / str(v["filePath"])).is_file()
    ]

    if args.dry_run:
        print(f"[DRY-RUN] Tổng video được chọn: {len(selected_videos)}")
        print(f"[DRY-RUN] Thư mục avatars: {avatars_dir}")
        print(f"[DRY-RUN] Số file video thiếu: {len(missing_files)}")
        print("[DRY-RUN] Nhãn:")
        for key in label_keys:
            slug, name, _ = build_label_spec(key)
            print(f"  - {key} -> {slug} ({name})")
        print(f"[DRY-RUN] Tác giả ({len(author_specs)}):")
        for spec in author_specs.values():
            print(f"  - {spec.username:<24} {spec.email:<40} {spec.display_name}")
        return

    label_ids_by_key = await ensure_labels(label_keys)
    users_by_source = await ensure_authors(author_specs, password=password)

    avatar_files: dict[str, tuple[Path, str]] = {}
    if not args.skip_avatars:
        avatar_files = await download_avatars(
            author_specs=author_specs,
            avatars_dir=avatars_dir,
            redownload=args.redownload_avatars,
        )

    existing_captions: set[tuple[UUID, str]] = set()
    uploading_video_ids: dict[tuple[UUID, str], UUID] = {}
    if not args.no_skip_existing:
        existing_captions, uploading_video_ids = await load_existing_videos(
            [user.id for user in users_by_source.values()]
        )
        if uploading_video_ids:
            print(
                f"[RESUME] Tìm thấy {len(uploading_video_ids)} video đang ở trạng thái "
                "UPLOADING sẽ lấy lại upload URL để tải tiếp."
            )

    api_timeout = httpx.Timeout(60.0, connect=10.0)
    storage_timeout = httpx.Timeout(300.0, connect=15.0)
    async with (
        httpx.AsyncClient(timeout=api_timeout) as api_client,
        httpx.AsyncClient(timeout=storage_timeout) as storage_client,
    ):
        token_manager = TokenManager(
            client=api_client,
            api_url=api_url,
            password=password,
        )

        if not args.skip_avatars:
            await upload_avatars(
                api_client=api_client,
                storage_client=storage_client,
                token_manager=token_manager,
                api_url=api_url,
                author_specs=author_specs,
                users_by_source=users_by_source,
                avatar_files=avatar_files,
                refresh_avatars=args.refresh_avatars,
            )

        semaphore = asyncio.Semaphore(max(1, args.concurrency))
        total = len(selected_videos)
        tasks = [
            upload_single_video(
                index=idx,
                total=total,
                video=video,
                base_dir=base_dir,
                api_url=api_url,
                api_client=api_client,
                storage_client=storage_client,
                token_manager=token_manager,
                author_specs=author_specs,
                users_by_source=users_by_source,
                label_ids_by_key=label_ids_by_key,
                existing_captions=existing_captions,
                uploading_video_ids=uploading_video_ids,
                skip_existing=not args.no_skip_existing,
                semaphore=semaphore,
            )
            for idx, video in enumerate(selected_videos, start=1)
        ]
        statuses = await asyncio.gather(*tasks)

    stats = SeedStats(
        uploaded=statuses.count("uploaded"),
        skipped=statuses.count("skipped"),
        failed=statuses.count("failed"),
    )
    print(
        f"\n[DONE] Video uploaded: {stats.uploaded}, "
        f"skipped: {stats.skipped}, failed: {stats.failed}"
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Tạo labels, tài khoản tác giả (email ảo, tự active), "
            "tải/upload avatar và upload video từ JSON qua API."
        )
    )
    parser.add_argument(
        "--api-url",
        default=DEFAULT_API_URL,
        help=f"Backend API base URL (mặc định: {DEFAULT_API_URL}).",
    )
    parser.add_argument(
        "--json-path",
        default=str(DEFAULT_JSON_PATH),
        help=f"Đường dẫn file JSON (mặc định: {DEFAULT_JSON_PATH}).",
    )
    parser.add_argument(
        "--avatars-dir",
        default=str(DEFAULT_AVATARS_DIR),
        help=f"Thư mục lưu ảnh đại diện tải về (mặc định: {DEFAULT_AVATARS_DIR}).",
    )
    parser.add_argument(
        "--email-domain",
        default=DEFAULT_EMAIL_DOMAIN,
        help=f"Tên miền email ảo (mặc định: {DEFAULT_EMAIL_DOMAIN}).",
    )
    parser.add_argument(
        "--password",
        default=DEFAULT_PASSWORD,
        help="Mật khẩu chung cho các tài khoản tác giả.",
    )
    parser.add_argument(
        "--offset",
        type=int,
        default=0,
        help="Vị trí bắt đầu trong danh sách video (mặc định: 0).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Số lượng video tối đa cần xử lý (mặc định: tất cả).",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=DEFAULT_CONCURRENCY,
        help=f"Số video upload đồng thời (mặc định: {DEFAULT_CONCURRENCY}).",
    )
    parser.add_argument(
        "--no-skip-existing",
        action="store_true",
        help="Không bỏ qua video trùng caption đã tồn tại của tác giả.",
    )
    parser.add_argument(
        "--skip-avatars",
        action="store_true",
        help="Bỏ qua bước tải và upload avatar.",
    )
    parser.add_argument(
        "--refresh-avatars",
        action="store_true",
        help="Upload lại avatar từ tmp/avatars ngay cả khi user đã có avatar nội bộ.",
    )
    parser.add_argument(
        "--redownload-avatars",
        action="store_true",
        help="Tải lại toàn bộ avatar từ URL nguồn dù file đã có trong tmp/avatars.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Chỉ kiểm tra dữ liệu, không ghi DB hay gọi API upload.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.offset < 0:
        raise SystemExit("--offset phải >= 0.")
    if args.limit is not None and args.limit < 0:
        raise SystemExit("--limit phải >= 0.")
    asyncio.run(run_seed(args))


if __name__ == "__main__":
    main()

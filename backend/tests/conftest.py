from collections.abc import AsyncGenerator, Generator

import pytest
import pytest_asyncio
from aiosmtplib.errors import SMTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.dependencies import get_db, get_email_service, get_storage_service
from app.main import app
from app.models.base import Base

# Dùng SQLite trong RAM
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


class FakeStorageService:
    def __init__(self) -> None:
        self.files: set[str] = set()
        self.fail_presign: bool = False
        self.fail_delete_keys: list[str] = []
        self.deleted_keys: list[str] = []

    async def generate_presigned_upload_url(
        self, key: str, content_type: str, expires_in: int
    ) -> str:
        if self.fail_presign:
            raise RuntimeError("Storage presign error")
        return f"https://fake-storage.local/upload/{key}?ct={content_type}&exp={expires_in}"

    async def file_exists(self, key: str) -> bool:
        return key in self.files

    async def list_files(self, prefix: str) -> list[dict[str, str]]:
        return [{"key": key} for key in sorted(self.files) if key.startswith(prefix)]

    async def delete_files_batch(self, keys: list[str]) -> list[str]:
        if self.fail_delete_keys:
            return self.fail_delete_keys
        self.deleted_keys.extend(keys)
        for key in keys:
            self.files.discard(key)
        return []


class FakeEmailService:
    def __init__(self) -> None:
        self.sent_otps: dict[str, list[str]] = {}
        self.fail_send: bool = False

    async def send_verification_otp(self, recipient: str, otp: str) -> None:
        if self.fail_send:
            raise SMTPException("SMTP error")
        self.sent_otps.setdefault(recipient, []).append(otp)

    def get_latest_otp(self, recipient: str) -> str:
        return self.sent_otps[recipient][-1]


@pytest.fixture
def fake_storage() -> Generator[FakeStorageService, None, None]:
    storage = FakeStorageService()
    yield storage
    storage.files.clear()
    storage.deleted_keys.clear()
    storage.fail_delete_keys.clear()


@pytest.fixture
def fake_email() -> Generator[FakeEmailService, None, None]:
    email_service = FakeEmailService()
    yield email_service
    email_service.sent_otps.clear()


@pytest_asyncio.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine(TEST_DATABASE_URL, future=True)
    async_session = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False
    )

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with async_session() as session:
        yield session

    await engine.dispose()


@pytest_asyncio.fixture
async def client(
    db_session: AsyncSession,
    fake_storage: FakeStorageService,
    fake_email: FakeEmailService,
) -> AsyncGenerator[AsyncClient, None]:
    # Override DB, Storage và Email sang bản giả lập trong RAM
    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_storage_service] = lambda: fake_storage
    app.dependency_overrides[get_email_service] = lambda: fake_email

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac

    app.dependency_overrides.clear()

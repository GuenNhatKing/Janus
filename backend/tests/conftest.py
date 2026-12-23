from collections.abc import AsyncGenerator, Generator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.dependencies import get_db, get_storage_service
from app.core.exceptions import StorageError
from app.main import app
from app.models.base import Base

# Dùng SQLite trong RAM
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


class FakeStorageService:
    def __init__(self) -> None:
        self.files: set[str] = set()
        self.file_sizes: dict[str, int] = {}
        self.file_contents: dict[str, bytes] = {}
        self.fail_presign: bool = False
        self.fail_delete_keys: list[str] = []
        self.deleted_keys: list[str] = []

    async def generate_presigned_upload_url(
        self, key: str, content_type: str, expires_in: int
    ) -> str:
        if self.fail_presign:
            raise RuntimeError("Storage presign error")
        return (
            f"https://fake-storage.local/upload/{key}"
            f"?ct={content_type}&exp={expires_in}"
        )

    async def generate_presigned_download_url(
        self, key: str, expires_in: int = 600
    ) -> str:
        if self.fail_presign:
            raise RuntimeError("Storage presign error")
        return f"https://fake-storage.local/download/{key}?exp={expires_in}"

    async def download_bytes(self, key: str) -> bytes:
        if key not in self.file_contents:
            raise StorageError(f"Object not found: {key}")
        return self.file_contents[key]

    async def file_exists(self, key: str) -> bool:
        return key in self.files

    async def get_file_size(self, key: str) -> int | None:
        if key not in self.files:
            return None
        return self.file_sizes.get(key, 1024 * 1024)

    async def list_files(self, prefix: str) -> list[dict[str, str]]:
        return [{"key": key} for key in sorted(self.files) if key.startswith(prefix)]

    async def delete_files_batch(self, keys: list[str]) -> list[str]:
        if self.fail_delete_keys:
            return self.fail_delete_keys
        self.deleted_keys.extend(keys)
        for key in keys:
            self.files.discard(key)
            self.file_sizes.pop(key, None)
            self.file_contents.pop(key, None)
        return []


@pytest.fixture
def fake_storage() -> Generator[FakeStorageService, None, None]:
    storage = FakeStorageService()
    yield storage
    storage.files.clear()
    storage.file_sizes.clear()
    storage.file_contents.clear()
    storage.deleted_keys.clear()
    storage.fail_delete_keys.clear()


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
) -> AsyncGenerator[AsyncClient, None]:
    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_storage_service] = lambda: fake_storage

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac

    app.dependency_overrides.clear()

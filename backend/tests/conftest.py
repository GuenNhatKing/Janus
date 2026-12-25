import fnmatch
import json
from collections.abc import AsyncGenerator, Generator
from typing import Any

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from pgvector.sqlalchemy import VECTOR
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from app.core.dependencies import get_db, get_redis_service, get_storage_service
from app.core.exceptions import StorageError
from app.main import app
from app.models.base import Base
from app.services.redis_services import RedisService
from app.services.video_tracking_services import (
    TRACKING_EVENT_SCRIPT,
    ZADD_TRIM_SORTED_SET_SCRIPT,
)


@compiles(VECTOR, "sqlite")
def compile_vector_sqlite(type_: Any, compiler: Any, **kw: Any) -> str:
    return "TEXT"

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
        self.copied_files: list[tuple[str, str]] = []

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

    async def generate_presigned_download_urls(
        self, keys: list[str], expires_in: int = 3600
    ) -> dict[str, str]:
        if not keys:
            return {}
        if self.fail_presign:
            raise RuntimeError("Storage presign error")
        return {
            key: f"https://fake-storage.local/download/{key}?exp={expires_in}"
            for key in dict.fromkeys(keys)
        }

    async def copy_file(self, source_key: str, destination_key: str) -> None:
        if source_key not in self.files:
            raise StorageError(f"Object not found: {source_key}")
        self.files.add(destination_key)
        if source_key in self.file_sizes:
            self.file_sizes[destination_key] = self.file_sizes[source_key]
        if source_key in self.file_contents:
            self.file_contents[destination_key] = self.file_contents[source_key]
        self.copied_files.append((source_key, destination_key))

    async def delete_file(self, key: str) -> None:
        if key in self.fail_delete_keys:
            raise StorageError(f"Failed to delete object: {key}")
        self.deleted_keys.append(key)
        self.files.discard(key)
        self.file_sizes.pop(key, None)
        self.file_contents.pop(key, None)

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


class FakeRedisPipeline:
    def __init__(self, client: "FakeRedisClient") -> None:
        self._client = client
        self._ops: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def hget(self, key: str, field: str) -> "FakeRedisPipeline":
        self._ops.append(("hget", (key, field), {}))
        return self

    def hset(
        self,
        key: str,
        field: str | None = None,
        value: Any = None,
        mapping: dict[str, Any] | None = None,
    ) -> "FakeRedisPipeline":
        self._ops.append(("hset", (key, field, value), {"mapping": mapping}))
        return self

    def hsetnx(self, key: str, field: str, value: Any) -> "FakeRedisPipeline":
        self._ops.append(("hsetnx", (key, field, value), {}))
        return self

    def hgetall(self, key: str) -> "FakeRedisPipeline":
        self._ops.append(("hgetall", (key,), {}))
        return self

    def zadd(self, key: str, mapping: dict[str, float]) -> "FakeRedisPipeline":
        self._ops.append(("zadd", (key, mapping), {}))
        return self

    def zrem(self, key: str, *members: str) -> "FakeRedisPipeline":
        self._ops.append(("zrem", (key, *members), {}))
        return self

    def zrange(
        self,
        key: str,
        start: int,
        end: int,
        withscores: bool = False,
    ) -> "FakeRedisPipeline":
        self._ops.append(("zrange", (key, start, end), {"withscores": withscores}))
        return self

    def zrevrange(
        self,
        key: str,
        start: int,
        end: int,
        withscores: bool = False,
    ) -> "FakeRedisPipeline":
        self._ops.append(("zrevrange", (key, start, end), {"withscores": withscores}))
        return self

    def delete(self, *keys: str) -> "FakeRedisPipeline":
        self._ops.append(("delete", keys, {}))
        return self

    def rpoplpush(self, src: str, dst: str) -> "FakeRedisPipeline":
        self._ops.append(("rpoplpush", (src, dst), {}))
        return self

    def lrem(self, key: str, count: int, value: str) -> "FakeRedisPipeline":
        self._ops.append(("lrem", (key, count, value), {}))
        return self

    def eval(
        self,
        script: str,
        numkeys: int,
        *keys_and_args: Any,
    ) -> "FakeRedisPipeline":
        self._ops.append(("eval", (script, numkeys, *keys_and_args), {}))
        return self

    async def execute(self) -> list[Any]:
        results: list[Any] = []
        for method_name, args, kwargs in self._ops:
            method = getattr(self._client, method_name)
            results.append(await method(*args, **kwargs))
        self._ops.clear()
        return results


class FakeRedisClient:
    def __init__(self) -> None:
        self.strings: dict[str, str] = {}
        self.hashes: dict[str, dict[str, str]] = {}
        self.lists: dict[str, list[str]] = {}
        self.zsets: dict[str, dict[str, float]] = {}
        self.ttls: dict[str, int] = {}
        self.enqueued_jobs: list[dict[str, Any]] = []
        self.fail_error: Exception | None = None

    def _check_error(self) -> None:
        if self.fail_error is not None:
            raise self.fail_error

    def pipeline(self, transaction: bool = True) -> FakeRedisPipeline:
        return FakeRedisPipeline(self)

    def clear(self) -> None:
        self.strings.clear()
        self.hashes.clear()
        self.lists.clear()
        self.zsets.clear()
        self.ttls.clear()
        self.enqueued_jobs.clear()
        self.fail_error = None

    async def set(
        self,
        key: str,
        value: Any,
        ex: int | None = None,
        nx: bool = False,
    ) -> bool:
        self._check_error()
        if nx and key in self.strings:
            return False
        self.strings[key] = str(value)
        if ex is not None:
            self.ttls[key] = ex
        return True

    async def get(self, key: str) -> str | None:
        self._check_error()
        return self.strings.get(key)

    async def exists(self, key: str) -> int:
        self._check_error()
        present = (
            key in self.strings
            or key in self.hashes
            or key in self.lists
            or key in self.zsets
        )
        return 1 if present else 0

    async def expire(self, key: str, seconds: int) -> bool:
        self._check_error()
        if await self.exists(key):
            self.ttls[key] = seconds
            return True
        return False

    async def delete(self, *keys: str) -> int:
        self._check_error()
        removed = 0
        for key in keys:
            existed = False
            for store in (self.strings, self.hashes, self.lists, self.zsets):
                if key in store:
                    del store[key]
                    existed = True
            self.ttls.pop(key, None)
            if existed:
                removed += 1
        return removed

    async def scan_iter(self, match: str = "*") -> AsyncGenerator[str, None]:
        self._check_error()
        all_keys = (
            set(self.strings)
            | set(self.hashes)
            | set(self.lists)
            | set(self.zsets)
        )
        for key in sorted(all_keys):
            if fnmatch.fnmatch(key, match):
                yield key

    async def hget(self, key: str, field: str) -> str | None:
        self._check_error()
        return self.hashes.get(key, {}).get(field)

    async def hset(
        self,
        key: str,
        field: str | None = None,
        value: Any = None,
        mapping: dict[str, Any] | None = None,
    ) -> int:
        self._check_error()
        target = self.hashes.setdefault(key, {})
        added = 0
        if field is not None:
            if field not in target:
                added += 1
            target[field] = str(value)
        if mapping is not None:
            for map_field, map_value in mapping.items():
                if map_field not in target:
                    added += 1
                target[map_field] = str(map_value)
        return added

    async def hsetnx(self, key: str, field: str, value: Any) -> int:
        self._check_error()
        target = self.hashes.setdefault(key, {})
        if field in target:
            return 0
        target[field] = str(value)
        return 1

    async def hincrby(self, key: str, field: str, amount: int) -> int:
        self._check_error()
        target = self.hashes.setdefault(key, {})
        new_value = int(target.get(field, 0)) + int(amount)
        target[field] = str(new_value)
        return new_value

    async def hgetall(self, key: str) -> dict[str, str]:
        self._check_error()
        return dict(self.hashes.get(key, {}))

    async def lpush(self, key: str, *values: str) -> int:
        self._check_error()
        target = self.lists.setdefault(key, [])
        for value in values:
            target.insert(0, str(value))
        return len(target)

    async def lrange(self, key: str, start: int, end: int) -> list[str]:
        self._check_error()
        items = self.lists.get(key, [])
        if not items:
            return []
        stop = None if end == -1 else end + 1
        return items[start:stop]

    async def rpoplpush(self, src: str, dst: str) -> str | None:
        self._check_error()
        source_list = self.lists.get(src)
        if not source_list:
            return None
        value = source_list.pop()
        if not source_list:
            self.lists.pop(src, None)
        self.lists.setdefault(dst, []).insert(0, value)
        return value

    async def lrem(self, key: str, count: int, value: str) -> int:
        self._check_error()
        items = self.lists.get(key)
        if not items:
            return 0
        removed = 0
        if count == 0:
            new_items = [item for item in items if item != value]
            removed = len(items) - len(new_items)
            items[:] = new_items
        elif count > 0:
            idx = 0
            while idx < len(items) and removed < count:
                if items[idx] == value:
                    items.pop(idx)
                    removed += 1
                else:
                    idx += 1
        else:
            limit = -count
            idx = len(items) - 1
            while idx >= 0 and removed < limit:
                if items[idx] == value:
                    items.pop(idx)
                    removed += 1
                idx -= 1
        if not items:
            self.lists.pop(key, None)
        return removed

    def _sorted_zset_items(
        self,
        key: str,
        reverse: bool = False,
    ) -> list[tuple[str, float]]:
        zset = self.zsets.get(key, {})
        items = sorted(zset.items(), key=lambda item: (item[1], item[0]))
        if reverse:
            items.reverse()
        return items

    async def enqueue_job(
        self,
        function_name: str,
        *args: Any,
        _job_id: str | None = None,
        _queue_name: str = "arq:queue",
        _expires: Any = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        self._check_error()
        job = {
            "function_name": function_name,
            "args": args,
            "kwargs": kwargs,
            "job_id": _job_id,
            "queue_name": _queue_name,
            "expires": _expires,
        }
        self.enqueued_jobs.append(job)
        if _job_id is not None:
            self.zsets.setdefault(_queue_name, {})[str(_job_id)] = 1.0
        return job

    async def zadd(self, key: str, mapping: dict[str, float]) -> int:
        self._check_error()
        zset = self.zsets.setdefault(key, {})
        added = 0
        for member, score in mapping.items():
            member_str = str(member)
            if member_str not in zset:
                added += 1
            zset[member_str] = float(score)
        return added

    async def zincrby(self, key: str, amount: float, member: str) -> float:
        self._check_error()
        zset = self.zsets.setdefault(key, {})
        new_score = zset.get(str(member), 0.0) + float(amount)
        zset[str(member)] = new_score
        return new_score

    async def zrem(self, key: str, *members: str) -> int:
        self._check_error()
        zset = self.zsets.get(key)
        if not zset:
            return 0
        removed = 0
        for member in members:
            if zset.pop(str(member), None) is not None:
                removed += 1
        if not zset:
            self.zsets.pop(key, None)
        return removed

    async def zrange(
        self,
        key: str,
        start: int,
        end: int,
        withscores: bool = False,
    ) -> list[Any]:
        self._check_error()
        items = self._sorted_zset_items(key, reverse=False)
        if not items:
            return []
        stop = None if end == -1 else end + 1
        sliced = items[start:stop]
        if withscores:
            return sliced
        return [member for member, _ in sliced]

    async def zrevrange(
        self,
        key: str,
        start: int,
        end: int,
        withscores: bool = False,
    ) -> list[Any]:
        self._check_error()
        items = self._sorted_zset_items(key, reverse=True)
        if not items:
            return []
        stop = None if end == -1 else end + 1
        sliced = items[start:stop]
        if withscores:
            return sliced
        return [member for member, _ in sliced]

    async def zcard(self, key: str) -> int:
        self._check_error()
        return len(self.zsets.get(key, {}))

    async def zremrangebyrank(self, key: str, start: int, end: int) -> int:
        self._check_error()
        items = self._sorted_zset_items(key, reverse=False)
        if not items:
            return 0
        length = len(items)
        if start < 0:
            start = max(length + start, 0)
        if end < 0:
            end = length + end
        if end < start or start >= length:
            return 0
        to_remove = items[start : end + 1]
        zset = self.zsets[key]
        for member, _ in to_remove:
            zset.pop(member, None)
        if not zset:
            self.zsets.pop(key, None)
        return len(to_remove)

    async def eval(
        self,
        script: str,
        numkeys: int,
        *keys_and_args: Any,
    ) -> Any:
        self._check_error()
        keys = keys_and_args[:numkeys]
        args = keys_and_args[numkeys:]

        if script == ZADD_TRIM_SORTED_SET_SCRIPT:
            key = keys[0]
            score = float(args[0])
            member = str(args[1])
            max_items = int(args[2])
            await self.zadd(key, {member: score})
            if await self.zcard(key) > max_items:
                await self.zremrangebyrank(key, 0, -(max_items + 1))
            return 1

        if script == TRACKING_EVENT_SCRIPT:
            (
                dedup_key,
                events_key,
                seen_key,
                stats_key,
                trending_key,
                user_labels_key,
            ) = keys
            dedup_ttl = int(args[0])
            event_json = str(args[1])
            user_id = str(args[2])
            video_id = str(args[3])
            timestamp_ms = float(args[4])
            seen_ttl = int(args[5])
            qualified_view = str(args[6])
            stats_video_id = str(args[7])
            action = str(args[8])
            replay_count = int(args[9])
            points = float(args[10])
            user_labels_ttl = int(args[11])

            if not await self.set(dedup_key, "1", ex=dedup_ttl, nx=True):
                return 0

            await self.lpush(events_key, event_json)

            if user_id and video_id and action == "VIEW":
                await self.zadd(seen_key, {video_id: timestamp_ms})
                if await self.zcard(seen_key) > 200:
                    await self.zremrangebyrank(seen_key, 0, -201)
                await self.expire(seen_key, seen_ttl)

            if qualified_view == "1" and stats_video_id:
                if action == "VIEW":
                    await self.hincrby(stats_key, "view", 1)
                    if replay_count > 0:
                        await self.hincrby(stats_key, "replay", replay_count)
                elif action == "LIKE":
                    await self.hincrby(stats_key, "like", 1)
                elif action == "COMMENT":
                    await self.hincrby(stats_key, "comment", 1)
                elif action == "FOLLOW":
                    await self.hincrby(stats_key, "follow", 1)

                labels_raw = await self.hget(stats_key, "labels") or "[]"
                for label_id in json.loads(labels_raw):
                    await self.zincrby(trending_key, points, label_id)
                    await self.zincrby(user_labels_key, points, label_id)

            if await self.exists(user_labels_key):
                await self.expire(user_labels_key, user_labels_ttl)

            return 1

        raise NotImplementedError("Unsupported Lua script in FakeRedisClient")


@pytest.fixture
def fake_redis() -> Generator[FakeRedisClient, None, None]:
    redis_client = FakeRedisClient()
    yield redis_client
    redis_client.clear()


@pytest.fixture
def fake_storage() -> Generator[FakeStorageService, None, None]:
    storage = FakeStorageService()
    yield storage
    storage.files.clear()
    storage.file_sizes.clear()
    storage.file_contents.clear()
    storage.deleted_keys.clear()
    storage.fail_delete_keys.clear()
    storage.copied_files.clear()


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
    fake_redis: FakeRedisClient,
) -> AsyncGenerator[AsyncClient, None]:
    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_storage_service] = lambda: fake_storage
    app.dependency_overrides[get_redis_service] = lambda: RedisService(fake_redis)

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        yield ac

    app.dependency_overrides.clear()

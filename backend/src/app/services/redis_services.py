import json
from typing import Any

from redis.asyncio import Redis


class RedisService:
    def __init__(self, client: Redis) -> None:
        self.client = client

    async def set_cache(
        self,
        key: str,
        value: Any,
        expire_seconds: int = 3600,
    ) -> bool:
        if isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=False)

        result = await self.client.set(key, value, ex=expire_seconds)
        return bool(result)

    async def get_cache(self, key: str, is_json: bool = False) -> Any | None:
        data = await self.client.get(key)
        if data is None:
            return None

        if is_json:
            try:
                return json.loads(data)
            except json.JSONDecodeError:
                return data

        return data

    async def delete_cache(self, key: str) -> int:
        return await self.client.delete(key)

    async def delete_by_pattern(self, pattern: str) -> int:
        keys = [key async for key in self.client.scan_iter(match=pattern)]
        if not keys:
            return 0

        return await self.client.delete(*keys)

    async def set_hash_data(
        self,
        name: str,
        mapping: dict[str, Any],
        expire_seconds: int | None = None,
    ) -> None:
        await self.client.hset(name, mapping=mapping)
        if expire_seconds is not None:
            await self.client.expire(name, expire_seconds)

    async def get_hash_all(self, name: str) -> dict[str, str]:
        return await self.client.hgetall(name)

    async def get_hash_field(self, name: str, field: str) -> str | None:
        return await self.client.hget(name, field)

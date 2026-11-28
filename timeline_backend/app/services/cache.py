import asyncio
import json
import logging
import time
from abc import ABC, abstractmethod
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)


class CacheBackend(ABC):
    """Abstract async cache interface for single-node and distributed backends."""

    @abstractmethod
    async def get(self, key: str) -> Optional[Any]:
        ...

    @abstractmethod
    async def set(self, key: str, value: Any, ttl_seconds: Optional[int] = None) -> None:
        ...

    @abstractmethod
    async def delete(self, key: str) -> None:
        ...

    async def ping(self) -> bool:
        return True

    async def close(self) -> None:
        return None


class InMemoryTTLCache(CacheBackend):
    """Bounded async-safe in-memory TTL cache with oldest-entry eviction."""

    def __init__(self, default_ttl: int = 1800, max_entries: int = 512):
        self.default_ttl = default_ttl
        self.max_entries = max_entries
        self._store: Dict[str, Tuple[float, Any]] = {}
        self._lock = asyncio.Lock()

    async def get(self, key: str) -> Optional[Any]:
        now = time.monotonic()
        async with self._lock:
            entry = self._store.get(key)
            if not entry:
                return None
            expires_at, value = entry
            if now >= expires_at:
                self._store.pop(key, None)
                return None
            return value

    async def set(self, key: str, value: Any, ttl_seconds: Optional[int] = None) -> None:
        ttl = self.default_ttl if ttl_seconds is None else ttl_seconds
        expires_at = time.monotonic() + ttl
        async with self._lock:
            if key not in self._store and len(self._store) >= self.max_entries:
                oldest_key = min(self._store, key=lambda k: self._store[k][0])
                self._store.pop(oldest_key, None)
            self._store[key] = (expires_at, value)

    async def delete(self, key: str) -> None:
        async with self._lock:
            self._store.pop(key, None)


class RedisCache(CacheBackend):
    """Optional distributed Redis cache backend."""

    def __init__(self, redis_url: str, default_ttl: int = 1800):
        import redis.asyncio as aioredis  # type: ignore

        self.default_ttl = default_ttl
        self._client = aioredis.from_url(redis_url, decode_responses=True)

    async def get(self, key: str) -> Optional[Any]:
        raw = await self._client.get(key)
        return json.loads(raw) if raw is not None else None

    async def set(self, key: str, value: Any, ttl_seconds: Optional[int] = None) -> None:
        ttl = self.default_ttl if ttl_seconds is None else ttl_seconds
        await self._client.set(key, json.dumps(value), ex=ttl)

    async def delete(self, key: str) -> None:
        await self._client.delete(key)

    async def ping(self) -> bool:
        try:
            return bool(await self._client.ping())
        except Exception:
            return False

    async def close(self) -> None:
        await self._client.aclose()


def create_cache_backend(
    redis_url: Optional[str] = None,
    default_ttl: int = 1800,
    max_entries: int = 512,
) -> CacheBackend:
    """Create RedisCache when REDIS_URL is configured and available, else InMemoryTTLCache."""
    if redis_url:
        try:
            return RedisCache(redis_url=redis_url, default_ttl=default_ttl)
        except ImportError:
            logger.warning("REDIS_URL is set but redis package is not installed; falling back to InMemoryTTLCache.")
    return InMemoryTTLCache(default_ttl=default_ttl, max_entries=max_entries)

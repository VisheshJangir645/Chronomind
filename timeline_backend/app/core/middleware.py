import asyncio
import logging
import time
import uuid
from collections import defaultdict, deque
from typing import Deque, Dict, Iterable, Optional

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger(__name__)


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Attaches a unique X-Request-ID header to every request/response."""

    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Sliding-window per-IP rate limiter with optional Redis backing for multi-replica deployments.
    Skips health/readiness probes so orchestrators are never throttled.
    """

    EXEMPT_PATHS = frozenset({"/health", "/ready", "/docs", "/openapi.json"})

    def __init__(
        self,
        app,
        max_requests: int = 120,
        window_seconds: int = 60,
        redis_url: Optional[str] = None,
        trust_x_forwarded_for: bool = False,
        trusted_proxies: Optional[Iterable[str]] = None,
    ):
        super().__init__(app)
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.trust_x_forwarded_for = trust_x_forwarded_for
        self.trusted_proxies = frozenset(trusted_proxies or ())
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()
        self._redis = None
        if redis_url:
            try:
                import redis.asyncio as aioredis  # type: ignore

                self._redis = aioredis.from_url(redis_url, decode_responses=True)
            except ImportError:
                logger.warning("REDIS_URL set but redis package not installed; using in-memory rate limiting.")

    def _client_key(self, request: Request) -> str:
        peer = request.client.host if request.client else "unknown"
        if self.trust_x_forwarded_for or peer in self.trusted_proxies:
            forwarded = request.headers.get("X-Forwarded-For")
            if forwarded:
                return forwarded.split(",")[0].strip()
        return peer

    async def _check_redis(self, key: str) -> Optional[int]:
        """Returns retry_after seconds if rate-limited, 0 if allowed, or None on Redis error."""
        if self._redis is None:
            return None
        try:
            bucket = int(time.time() // self.window_seconds)
            redis_key = f"rl:{key}:{bucket}"
            count = await self._redis.incr(redis_key)
            if count == 1:
                await self._redis.expire(redis_key, self.window_seconds)
            if count > self.max_requests:
                ttl = await self._redis.ttl(redis_key)
                return max(1, int(ttl) if ttl and ttl > 0 else self.window_seconds)
            return 0
        except Exception as e:
            logger.warning(f"Redis rate-limit check failed, falling back to memory: {e}")
            return None

    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path in self.EXEMPT_PATHS or self.max_requests <= 0:
            return await call_next(request)

        key = self._client_key(request)
        redis_retry = await self._check_redis(key)
        if redis_retry is not None:
            if redis_retry > 0:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Please retry later."},
                    headers={"Retry-After": str(redis_retry)},
                )
            return await call_next(request)

        now = time.monotonic()
        cutoff = now - self.window_seconds

        async with self._lock:
            timestamps = self._hits[key]
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()

            if len(timestamps) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - timestamps[0])))
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Please retry later."},
                    headers={"Retry-After": str(retry_after)},
                )

            timestamps.append(now)

        return await call_next(request)

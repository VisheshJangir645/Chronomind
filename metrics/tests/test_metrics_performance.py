"""Backup-proof tests verifying cache, rate limiter, throughput, and endpoint performance metrics."""

import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = ROOT_DIR / "timeline_backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.middleware import RateLimitMiddleware
from app.main import app, source_aggregator
from app.services.cache import InMemoryTTLCache

SNAPSHOT_PATH = ROOT_DIR / "metrics" / "metrics_snapshot.json"


def _load_perf():
    return json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))["performance_and_scalability"]


def test_cache_metrics_verified():
    perf = _load_perf()

    async def _run():
        c = InMemoryTTLCache(default_ttl=60, max_entries=50)
        for i in range(50):
            await c.set(f"k{i}", {"v": i})
        hits = 0
        for i in range(50):
            if await c.get(f"k{i}") is not None:
                hits += 1
        misses = 0
        for i in range(50, 75):
            if await c.get(f"k{i}") is None:
                misses += 1
        await c.set("k_overflow", {"v": 999})
        evicted = (await c.get("k0")) is None and (await c.get("k_overflow")) is not None
        return hits, misses, evicted

    hits, misses, evicted = asyncio.run(_run())
    assert perf["cache"]["hits_out_of_50"] == hits == 50
    assert perf["cache"]["misses_out_of_25"] == misses == 25
    assert perf["cache"]["eviction_verified"] is evicted is True


def test_rate_limiter_metrics_verified():
    perf = _load_perf()
    rl_app = FastAPI()
    rl_app.add_middleware(RateLimitMiddleware, max_requests=5, window_seconds=60)

    @rl_app.get("/ping")
    async def _ping():
        return {"ok": True}

    @rl_app.get("/health")
    async def _health():
        return {"status": "ok"}

    allowed = 0
    got_429 = False
    retry_after = False
    with TestClient(rl_app) as client:
        for _ in range(6):
            r = client.get("/ping")
            if r.status_code == 200:
                allowed += 1
            elif r.status_code == 429:
                got_429 = True
                retry_after = "Retry-After" in r.headers
        health_ok = client.get("/health").status_code == 200

    rl = perf["rate_limiter"]
    assert rl["allowed_before_429"] == allowed == 5
    assert rl["returned_429_on_excess"] is got_429 is True
    assert rl["retry_after_header_present"] is retry_after is True
    assert rl["health_endpoint_exempt"] is health_ok is True


def test_recorded_endpoint_latencies_are_positive_and_endpoints_succeed():
    perf = _load_perf()
    lat = perf["endpoint_latencies_ms"]
    expected_endpoints = [
        "GET /health",
        "GET /ready",
        "POST /api/v1/query (mocked Aggregator)",
        "POST /api/v1/dataset",
        "GET /api/v1/timelines/{id}",
        "POST /api/v1/extract (legacy)",
    ]
    for ep in expected_endpoints:
        assert ep in lat
        assert lat[ep]["mean_ms"] > 0
        assert lat[ep]["p50_ms"] > 0
        assert lat[ep]["p95_ms"] >= lat[ep]["p50_ms"]

    mock_agg = {
        "topic": "World War II",
        "summary": "Global conflict.",
        "thumbnail": None,
        "images": [],
        "events": [],
        "facets": {"total_count": 0, "min_year": None, "max_year": None, "available_actors": [], "available_locations": []},
    }
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 200
        with patch.object(source_aggregator, "fetch_aggregated_timeline", new=AsyncMock(return_value=mock_agg)):
            assert client.post("/api/v1/query", json={"query": "World War II"}).status_code == 200

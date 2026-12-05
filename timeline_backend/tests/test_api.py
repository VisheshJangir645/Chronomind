import os
import sys
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.middleware import RateLimitMiddleware
from app.main import app, shared_cache
from app.schemas import ChronoEvent, ConfidenceMetrics


client = TestClient(app)


# =====================================================================
# Schema Validation Tests
# =====================================================================
def test_confidence_metrics_bounds():
    valid = ConfidenceMetrics(
        overall_score=0.85,
        model_probability=0.9,
        source_agreement=0.5,
        temporal_consistency=1.0,
    )
    assert valid.overall_score == 0.85

    with pytest.raises(ValidationError):
        ConfidenceMetrics(
            overall_score=1.2,
            model_probability=0.9,
            source_agreement=0.5,
            temporal_consistency=1.0,
        )

    with pytest.raises(ValidationError):
        ConfidenceMetrics(
            overall_score=-0.1,
            model_probability=0.9,
            source_agreement=0.5,
            temporal_consistency=1.0,
        )


def test_chrono_event_excludes_embedding_on_serialization():
    ev = ChronoEvent(
        title="Test Event",
        description="Something happened in 1776.",
        date_normalized="1776-07-04",
        embedding=[0.1, 0.2, 0.3],
    )
    dumped = ev.model_dump()
    assert "embedding" not in dumped
    assert dumped["sources"] == ["Wikipedia"]
    assert dumped["conflict_flag"] is False


# =====================================================================
# Health, Readiness & Observability Tests
# =====================================================================
def test_health_and_readiness_endpoints_and_request_id():
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "version": "3.1.0", "mode": "query-and-dataset"}
    assert "X-Request-ID" in resp.headers

    ready = client.get("/ready")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready", "cache": "ok"}

    with patch.object(shared_cache, "ping", new=AsyncMock(return_value=False)):
        not_ready = client.get("/ready")
    assert not_ready.status_code == 503

    custom_id = client.get("/health", headers={"X-Request-ID": "trace-abc-123"})
    assert custom_id.headers["X-Request-ID"] == "trace-abc-123"


def test_rate_limiter_returns_429_when_exceeded():
    from fastapi import FastAPI

    limited_app = FastAPI()
    limited_app.add_middleware(RateLimitMiddleware, max_requests=2, window_seconds=60)

    @limited_app.get("/ping")
    def ping():
        return {"ok": True}

    @limited_app.get("/health")
    def health():
        return {"status": "ok"}

    local_client = TestClient(limited_app)
    assert local_client.get("/ping").status_code == 200
    assert local_client.get("/ping").status_code == 200
    blocked = local_client.get("/ping")
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers

    # Health probe remains exempt
    assert local_client.get("/health").status_code == 200


def test_rate_limiter_redis_path_fallback_and_forwarded_ip():
    from fastapi import FastAPI
    from unittest.mock import MagicMock

    app_rl = FastAPI()
    mw = RateLimitMiddleware(app_rl, max_requests=2, window_seconds=60)
    mock_redis = MagicMock()
    mock_redis.incr = AsyncMock(side_effect=[1, 2, 3])
    mock_redis.expire = AsyncMock(return_value=True)
    mock_redis.ttl = AsyncMock(return_value=42)
    mw._redis = mock_redis

    # Bypass Starlette middleware stack by testing _check_redis directly + fallback
    import asyncio
    assert asyncio.run(mw._check_redis("1.2.3.4")) == 0
    assert asyncio.run(mw._check_redis("1.2.3.4")) == 0
    assert asyncio.run(mw._check_redis("1.2.3.4")) == 42

    # Redis error returns None -> falls back to in-memory
    mock_redis.incr = AsyncMock(side_effect=RuntimeError("Redis down"))
    assert asyncio.run(mw._check_redis("1.2.3.4")) is None

    # Untrusted client cannot spoof X-Forwarded-For by default
    fake_req = MagicMock()
    fake_req.client.host = "198.51.100.9"
    fake_req.headers = {"X-Forwarded-For": "203.0.113.5, 10.0.0.1"}
    assert mw._client_key(fake_req) == "198.51.100.9"

    # Trusted proxy or explicit trust_x_forwarded_for honors X-Forwarded-For
    mw_trusted = RateLimitMiddleware(
        app_rl, max_requests=2, window_seconds=60, trusted_proxies=["10.0.0.1"]
    )
    proxy_req = MagicMock()
    proxy_req.client.host = "10.0.0.1"
    proxy_req.headers = {"X-Forwarded-For": "203.0.113.5, 10.0.0.1"}
    assert mw_trusted._client_key(proxy_req) == "203.0.113.5"


# =====================================================================
# /api/v1/query Endpoint Tests
# =====================================================================
def test_query_endpoint_success_full_payload():
    mock_data = {
        "topic": "World War I",
        "summary": "A global conflict centered in Europe.",
        "thumbnail": "https://upload.wikimedia.org/thumb.jpg",
        "images": ["https://upload.wikimedia.org/img1.jpg"],
        "events": [
            {
                "id": "ev-1",
                "date_normalized": "1914-06-28",
                "raw_date_string": "1914-06-28",
                "title": "Assassination of Archduke Franz Ferdinand",
                "description": "Archduke Franz Ferdinand was assassinated in Sarajevo on June 28, 1914.",
                "people": ["Archduke Franz Ferdinand"],
                "locations": ["Sarajevo"],
                "sources": ["Wikipedia", "Wikidata"],
                "relevance_score": 0.92,
                "related_to": None,
            },
            {
                "id": "ev-2",
                "date_normalized": "1918-11-11",
                "raw_date_string": "1918-11-11",
                "title": "Armistice of Compiègne",
                "description": "Germany signed an armistice ending fighting on November 11, 1918.",
                "people": ["Germany"],
                "locations": ["Compiègne"],
                "sources": ["Wikipedia"],
                "relevance_score": 0.88,
                "related_to": "Assassination of Archduke Franz Ferdinand",
            },
        ],
    }

    with patch("app.main.source_aggregator.fetch_aggregated_timeline", new=AsyncMock(return_value=mock_data)) as mock_agg:
        resp = client.post("/api/v1/query", json={"query": "World War I", "sources": ["wikipedia", "wikidata"]})
        mock_agg.assert_awaited_once_with("World War I", sources=["wikipedia", "wikidata"])

    assert resp.status_code == 200
    body = resp.json()
    assert body["topic"] == "World War I"
    assert body["total_count"] == 2
    assert len(body["events"]) == 2
    assert body["events"][0]["locations"] == ["Sarajevo"]
    assert body["events"][1]["related_to"] == "Assassination of Archduke Franz Ferdinand"


def test_query_endpoint_empty_validation_and_500():
    with patch(
        "app.main.source_aggregator.fetch_aggregated_timeline",
        new=AsyncMock(return_value={"events": [], "summary": "", "thumbnail": None}),
    ):
        resp = client.post("/api/v1/query", json={"query": "xyznonexistenttopic123"})
    assert resp.status_code == 200
    assert resp.json()["events"] == []

    assert client.post("/api/v1/query", json={}).status_code == 422

    with patch(
        "app.main.source_aggregator.fetch_aggregated_timeline",
        new=AsyncMock(side_effect=RuntimeError("Upstream timeout")),
    ):
        err = client.post("/api/v1/query", json={"query": "French Revolution"})
    assert err.status_code == 500
    assert "Upstream timeout" in err.json()["detail"]


# =====================================================================
# /api/v1/dataset & /api/v1/timelines/{dataset_id} Endpoint Tests
# =====================================================================
def test_dataset_upload_and_filtered_pagination():
    csv_payload = (
        "year,event,details,actors,place\n"
        "1969-07-20,Apollo 11 Landing,Neil Armstrong walked on the Moon.,Neil Armstrong;Buzz Aldrin,Moon\n"
        "44 BCE,Assassination of Caesar,Julius Caesar was assassinated in Rome.,Julius Caesar,Rome\n"
        "1789-07-14,Storming of the Bastille,Parisians stormed the Bastille in Paris.,Parisians,Paris\n"
    ).encode("utf-8")

    upload_resp = client.post(
        "/api/v1/dataset?page=1&page_size=2",
        files={"file": ("history.csv", csv_payload, "text/csv")},
        data={"source_name": "World Archive"},
    )
    assert upload_resp.status_code == 200
    body = upload_resp.json()
    assert body["topic"] == "World Archive"
    assert body["total_count"] == 3
    assert body["page"] == 1
    assert body["page_size"] == 2
    assert len(body["events"]) == 2
    # BCE sorted first
    assert body["events"][0]["date_normalized"] == "-0044-01-01"
    assert body["facets"]["min_year"] == -44
    assert body["facets"]["max_year"] == 1969
    dataset_id = body["dataset_id"]
    assert dataset_id

    # Page 2
    p2 = client.get(f"/api/v1/timelines/{dataset_id}?page=2&page_size=2")
    assert p2.status_code == 200
    assert len(p2.json()["events"]) == 1
    assert p2.json()["events"][0]["date_normalized"] == "1969-07-20"

    # Filter by actor
    actor_filter = client.get(f"/api/v1/timelines/{dataset_id}?actor=Armstrong")
    assert actor_filter.status_code == 200
    assert actor_filter.json()["total_count"] == 1
    assert actor_filter.json()["events"][0]["title"] == "Apollo 11 Landing"

    # Filter by year range
    range_filter = client.get(f"/api/v1/timelines/{dataset_id}?start_year=1700&end_year=1800")
    assert range_filter.status_code == 200
    assert range_filter.json()["total_count"] == 1
    assert range_filter.json()["events"][0]["title"] == "Storming of the Bastille"

    # Filter by keyword q and location
    q_filter = client.get(f"/api/v1/timelines/{dataset_id}?q=Bastille")
    assert q_filter.status_code == 200
    assert q_filter.json()["total_count"] == 1

    loc_filter = client.get(f"/api/v1/timelines/{dataset_id}?location=Rome")
    assert loc_filter.status_code == 200
    assert loc_filter.json()["total_count"] == 1
    assert loc_filter.json()["events"][0]["title"] == "Assassination of Caesar"

    no_match = client.get(f"/api/v1/timelines/{dataset_id}?q=NonexistentEvent")
    assert no_match.status_code == 200
    assert no_match.json()["total_count"] == 0
    assert no_match.json()["events"] == []

    # Invalid page_size returns 422
    assert client.get(f"/api/v1/timelines/{dataset_id}?page_size=500").status_code == 422

    # Missing dataset
    assert client.get("/api/v1/timelines/does-not-exist").status_code == 404


def test_dataset_upload_invalid_mapping_returns_400():
    resp = client.post(
        "/api/v1/dataset",
        files={"file": ("test.csv", b"a,b\n1,2\n", "text/csv")},
        data={"mapping": "{not-valid-json"},
    )
    assert resp.status_code == 400


# =====================================================================
# /api/v1/extract Endpoint Tests
# =====================================================================
def test_extract_endpoint_success_and_errors():
    fake_event = ChronoEvent(
        title="Crossing of the Delaware",
        description="In 1776, George Washington crossed the Delaware River.",
        date_normalized="1776-01-01",
        raw_date_string="1776-01-01",
        people=["George Washington"],
        locations=[],
        sources=["User Context"],
    )

    with patch("app.services.pipeline.MasterPipeline.process_document", return_value=[fake_event]):
        resp = client.post(
            "/api/v1/extract",
            json={"text": "In 1776, George Washington crossed the Delaware River."},
        )

    assert resp.status_code == 200
    assert len(resp.json()["events"]) == 1

    assert client.post("/api/v1/extract", json={}).status_code == 422

    with patch(
        "app.services.pipeline.MasterPipeline.process_document",
        side_effect=ValueError("Pipeline failure"),
    ):
        err = client.post("/api/v1/extract", json={"text": "Some text"})
    assert err.status_code == 500


def test_ready_returns_503_when_cache_unavailable():
    with patch("app.main.shared_cache.ping", new=AsyncMock(return_value=False)):
        resp = client.get("/ready")
    assert resp.status_code == 503
    assert "Cache backend unavailable" in resp.json()["detail"]


def test_timelines_missing_dataset_returns_404():
    resp = client.get("/api/v1/timelines/nonexistent-dataset-id")
    assert resp.status_code == 404


def test_lifespan_and_dataset_stream_error_paths():
    import json
    with TestClient(app) as tc:
        assert tc.get("/health").status_code == 200

        # Invalid mapping on /api/v1/dataset/stream -> 400
        bad_map = tc.post(
            "/api/v1/dataset/stream",
            files={"file": ("data.csv", b"date,title\n1776,Test\n", "text/csv")},
            data={"mapping": "{invalid-json"},
        )
        assert bad_map.status_code == 400

        # ValueError inside streaming ingest -> NDJSON error status 400
        with patch("app.main.dataset_ingestor.ingest", side_effect=ValueError("Too many rows")):
            with tc.stream(
                "POST",
                "/api/v1/dataset/stream",
                files={"file": ("data.csv", b"date,title\n1776,Test\n", "text/csv")},
            ) as stream_resp:
                assert stream_resp.status_code == 200
                items = [json.loads(line) for line in stream_resp.iter_lines() if line.strip()]
        assert items[-1]["type"] == "error"
        assert items[-1]["status"] == 400

        # Unexpected error inside /api/v1/dataset -> HTTP 500
        with patch("app.main.dataset_ingestor.ingest", side_effect=RuntimeError("Boom")):
            err = tc.post(
                "/api/v1/dataset",
                files={"file": ("data.csv", b"date,title\n1776,Test\n", "text/csv")},
            )
        assert err.status_code == 500

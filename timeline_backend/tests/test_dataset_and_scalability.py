import asyncio
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.config import Settings
from app.schemas import ColumnMapping
from app.services.cache import InMemoryTTLCache, create_cache_backend
from app.services.date_normalizer import date_sort_key, normalize_date_string
from app.services.dataset_ingestor import DatasetIngestor


# =====================================================================
# Cache Backend Tests
# =====================================================================
def test_in_memory_ttl_cache_expiration_eviction_and_delete():
    async def run():
        cache = InMemoryTTLCache(default_ttl=10, max_entries=2)
        await cache.set("a", {"v": 1}, ttl_seconds=10)
        await cache.set("b", {"v": 2}, ttl_seconds=10)
        assert await cache.get("a") == {"v": 1}

        # Evicts oldest ("a") when adding 3rd entry
        await cache.set("c", {"v": 3}, ttl_seconds=10)
        assert await cache.get("a") is None
        assert await cache.get("b") == {"v": 2}
        assert await cache.get("c") == {"v": 3}

        # Expired entry returns None
        await cache.set("expired", {"v": 4}, ttl_seconds=-1)
        assert await cache.get("expired") is None

        # Delete
        await cache.delete("b")
        assert await cache.get("b") is None

    asyncio.run(run())


def test_create_cache_backend_defaults_to_in_memory():
    backend = create_cache_backend(redis_url=None)
    assert isinstance(backend, InMemoryTTLCache)


# =====================================================================
# DateNormalizer Tests
# =====================================================================
def test_normalize_date_string_all_formats():
    assert normalize_date_string("1776-07-04") == ("1776-07-04", 1776)
    assert normalize_date_string("-0044-03-15") == ("-0044-03-15", -44)
    assert normalize_date_string("44 BCE") == ("-0044-01-01", -44)
    assert normalize_date_string("July 4, 1776") == ("1776-07-04", 1776)
    assert normalize_date_string("early 19th century") == ("1800-01-01", 1800)
    assert normalize_date_string("mid 20th century") == ("1934-01-01", 1934)
    assert normalize_date_string("late 18th century") == ("1767-01-01", 1767)
    assert normalize_date_string("during Mughal rule") == ("1526-04-20", 1526)
    assert normalize_date_string("three years later", anchor_year=1914) == ("1917-01-01", 1917)
    assert normalize_date_string("the following spring", anchor_year=1789) == ("1790-03-01", 1790)
    assert normalize_date_string("2 years earlier", anchor_year=-44) == ("-0046-01-01", -46)
    assert normalize_date_string("three years later") == ("Unknown", None)
    assert normalize_date_string("") == ("Unknown", None)
    assert normalize_date_string("no date here") == ("Unknown", None)


def test_date_sort_key_orders_bce_before_ce():
    dates = ["1969-07-20", "-0044-03-15", "0476-09-04", "-0753-04-21", "Unknown"]
    ordered = sorted(dates, key=date_sort_key)
    assert ordered == ["-0753-04-21", "-0044-03-15", "0476-09-04", "1969-07-20", "Unknown"]


# =====================================================================
# DatasetIngestor Format, Mapping, Deduplication & Guardrail Tests
# =====================================================================
def test_dataset_ingestor_json_jsonl_and_tsv():
    ingestor = DatasetIngestor()

    # JSON object wrapper
    json_bytes = json.dumps({
        "events": [
            {"date": "1945-05-08", "title": "VE Day", "description": "Germany surrendered in Europe."},
            {"date": "1945-05-08", "title": "VE Day", "description": "Duplicate row should be removed."},
        ]
    }).encode("utf-8")
    events, facets = ingestor.ingest(json_bytes, "ww2.json")
    assert len(events) == 1
    assert facets.total_count == 1

    # JSONL
    jsonl_bytes = (
        '{"year": "1914", "event": "WWI Begins", "summary": "Archduke Franz Ferdinand was assassinated in Sarajevo."}\n'
        '{"year": "1918", "event": "WWI Ends", "summary": "As a result, the Armistice was signed in Compiegne."}\n'
    ).encode("utf-8")
    jsonl_events, _ = ingestor.ingest(jsonl_bytes, "ww1.jsonl")
    assert len(jsonl_events) == 2
    assert jsonl_events[1]["related_to"] == "WWI Begins"

    # TSV with explicit ColumnMapping
    tsv_bytes = b"col_when\tcol_what\tcol_who\n1066\tBattle of Hastings\tWilliam the Conqueror\n"
    mapping = ColumnMapping(date="col_when", title="col_what", people="col_who")
    tsv_events, _ = ingestor.ingest(tsv_bytes, "normans.tsv", mapping=mapping)
    assert len(tsv_events) == 1
    assert tsv_events[0]["date_normalized"] == "1066-01-01"
    assert tsv_events[0]["people"] == ["William the Conqueror"]


def test_dataset_ingestor_arbitrary_schemas_and_nested_db_exports():
    ingestor = DatasetIngestor()

    # 1. Semicolon-delimited CSV with opaque column names + extra column
    opaque_csv = (
        "col_a;col_b;col_c;extra_tag\n"
        "1947-08-15;Independence;Mahatma Gandhi led the independence movement in New Delhi.;verified\n"
        "1950-01-26;Republic Day;The Constitution of India came into effect in New Delhi.;civic\n"
    ).encode("utf-8")
    events, facets = ingestor.ingest(opaque_csv, "opaque.csv")
    assert len(events) == 2
    assert events[0]["date_normalized"] == "1947-08-15"
    assert events[0]["title"] == "Independence"
    assert "Mahatma Gandhi" in events[0]["people"]
    assert "extra_tag: verified" in events[0]["key_facts"]
    assert events[0]["confidence"]["overall_score"] > 0.5
    assert "extra_tag" in facets.detected_columns

    # 2. Deeply nested DB export JSON
    nested_json = json.dumps({
        "database": {
            "archive_records": [
                {
                    "meta": {"when": "44 BCE", "region": "Rome"},
                    "headline": "Ides of March",
                    "narrative": "Julius Caesar was assassinated in Rome.",
                }
            ]
        }
    }).encode("utf-8")
    nested_events, _ = ingestor.ingest(nested_json, "db_export.json")
    assert len(nested_events) == 1
    assert nested_events[0]["date_normalized"] == "-0044-01-01"
    assert nested_events[0]["locations"] == ["Rome"]

    # 3. Dict-of-dicts JSON export keyed by ID
    dict_of_dicts = json.dumps({
        "rec_1": {"year": 1789, "subject": "Bastille", "notes": "Storming of the Bastille in Paris."},
        "rec_2": {"year": 1799, "subject": "Brumaire", "notes": "Napoleon seized power in France."},
    }).encode("utf-8")
    dod_events, _ = ingestor.ingest(dict_of_dicts, "keyed.json")
    assert len(dod_events) == 2
    assert dod_events[0]["date_normalized"] == "1789-01-01"


def test_dataset_ingestor_guardrails_size_and_row_limits(monkeypatch):
    ingestor = DatasetIngestor()

    monkeypatch.setattr("app.services.dataset_ingestor.settings", Settings(max_upload_bytes=20))
    with pytest.raises(ValueError, match="maximum allowed size"):
        ingestor.ingest(b"x" * 25, "big.csv")

    monkeypatch.setattr("app.services.dataset_ingestor.settings", Settings(max_dataset_rows=2))
    csv_3_rows = b"date,title\n1900,A\n1901,B\n1902,C\n"
    with pytest.raises(ValueError, match="maximum row limit"):
        ingestor.ingest(csv_3_rows, "many.csv")


def test_big_dataset_realtime_progress_streaming():
    from fastapi.testclient import TestClient
    from app.main import app

    total_rows = 3000
    lines = ["event_year,headline,summary,participants,region,archive_source"]
    for i in range(total_rows):
        year = 1000 + (i % 1000)
        lines.append(
            f"{year},Event #{i} Record,Historical chronicle entry {i} in Europe,Leader {i % 25},Europe,Archive {i % 3}"
        )
    big_csv = "\n".join(lines).encode("utf-8")

    # 1. Direct DatasetIngestor progress callbacks
    progress_events = []
    ingestor = DatasetIngestor()
    events, facets = ingestor.ingest(
        big_csv,
        "big_history_3000.csv",
        on_progress=lambda info: progress_events.append(info),
    )
    assert len(events) == total_rows
    assert facets.total_count == total_rows
    assert len(progress_events) >= 20
    percentages = [p["percent"] for p in progress_events]
    assert percentages == sorted(percentages)
    assert percentages[0] == 5
    assert percentages[-1] == 100

    # 2. Streaming NDJSON endpoint (/api/v1/dataset/stream)
    with TestClient(app) as client:
        with client.stream(
            "POST",
            "/api/v1/dataset/stream?page=1&page_size=25",
            files={"file": ("big_history_3000.csv", big_csv, "text/csv")},
        ) as resp:
            assert resp.status_code == 200
            chunks = [json.loads(line) for line in resp.iter_lines() if line.strip()]

    stream_progress = [c for c in chunks if c.get("type") == "progress"]
    stream_results = [c for c in chunks if c.get("type") == "result"]
    assert len(stream_progress) >= 20
    assert stream_progress[-1]["percent"] == 100
    assert stream_progress[-1]["processed"] == total_rows
    assert stream_progress[-1]["total"] == total_rows
    assert len(stream_results) == 1
    result_data = stream_results[0]["data"]
    assert result_data["total_count"] == total_rows
    assert len(result_data["events"]) == 25
    assert result_data["facets"]["detected_columns"] == [
        "event_year",
        "headline",
        "summary",
        "participants",
        "region",
        "archive_source",
    ]


def test_redis_cache_backend_with_mocked_redis():
    import types
    from unittest.mock import AsyncMock, MagicMock, patch
    from app.services.cache import RedisCache

    fake_client = MagicMock()
    fake_client.get = AsyncMock(side_effect=['{"ok": true}', None])
    fake_client.set = AsyncMock()
    fake_client.delete = AsyncMock()
    fake_client.ping = AsyncMock(return_value=True)
    fake_client.aclose = AsyncMock()

    fake_aioredis = types.ModuleType("redis.asyncio")
    fake_aioredis.from_url = MagicMock(return_value=fake_client)
    fake_redis_pkg = types.ModuleType("redis")
    fake_redis_pkg.asyncio = fake_aioredis

    with patch.dict(sys.modules, {"redis": fake_redis_pkg, "redis.asyncio": fake_aioredis}):
        cache = RedisCache("redis://localhost:6379/0", default_ttl=120)
        assert asyncio.run(cache.get("k1")) == {"ok": True}
        assert asyncio.run(cache.get("k2")) is None
        asyncio.run(cache.set("k1", {"ok": True}))
        asyncio.run(cache.delete("k1"))
        assert asyncio.run(cache.ping()) is True
        asyncio.run(cache.close())

    fake_client.set.assert_awaited_once()
    fake_client.delete.assert_awaited_once_with("k1")
    fake_client.aclose.assert_awaited_once()


def test_dataset_ingestor_empty_and_explicit_mapping():
    from app.schemas import ColumnMapping

    ingestor = DatasetIngestor()
    empty_events, empty_facets = ingestor.ingest(b"   ", "empty.csv")
    assert empty_events == []
    assert empty_facets.total_count == 0

    csv_bytes = b"when_col,what_col,who_col\n1815-06-18,Battle of Waterloo,Napoleon\n"
    mapping = ColumnMapping(date="when_col", title="what_col", people="who_col")
    events, facets = ingestor.ingest(csv_bytes, "custom.csv", mapping=mapping, source_name="Custom")
    assert len(events) == 1
    assert events[0]["date_normalized"] == "1815-06-18"
    assert events[0]["title"] == "Battle of Waterloo"
    assert facets.available_actors == ["Napoleon"]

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


def test_dataset_ingestor_guardrails_size_and_row_limits(monkeypatch):
    ingestor = DatasetIngestor()

    monkeypatch.setattr("app.services.dataset_ingestor.settings", Settings(max_upload_bytes=20))
    with pytest.raises(ValueError, match="maximum allowed size"):
        ingestor.ingest(b"x" * 25, "big.csv")

    monkeypatch.setattr("app.services.dataset_ingestor.settings", Settings(max_dataset_rows=2))
    csv_3_rows = b"date,title\n1900,A\n1901,B\n1902,C\n"
    with pytest.raises(ValueError, match="maximum row limit"):
        ingestor.ingest(csv_3_rows, "many.csv")

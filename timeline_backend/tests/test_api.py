import os
import sys
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.main import app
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
# Health Endpoint Tests
# =====================================================================
def test_health_endpoint():
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "version": "3.0.0", "mode": "query-driven"}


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
                "date": "1914-06-28",
                "title": "Assassination of Archduke Franz Ferdinand",
                "description": "Archduke Franz Ferdinand was assassinated in Sarajevo on June 28, 1914.",
                "people": ["Archduke Franz Ferdinand"],
                "location": "Sarajevo",
                "relevance_score": 0.92,
                "related_to": None,
            },
            {
                "date": "1918-11-11",
                "title": "Armistice of Compiègne",
                "description": "Germany signed an armistice ending fighting on November 11, 1918.",
                "people": ["Germany"],
                "location": "Compiègne",
                "relevance_score": 0.88,
                "related_to": "Assassination of Archduke Franz Ferdinand",
            },
        ],
    }

    with patch("app.main.wiki_retriever.fetch_historical_data", return_value=mock_data):
        resp = client.post("/api/v1/query", json={"query": "World War I"})

    assert resp.status_code == 200
    body = resp.json()
    assert body["topic"] == "World War I"
    assert body["summary"] == "A global conflict centered in Europe."
    assert body["thumbnail"] == "https://upload.wikimedia.org/thumb.jpg"
    assert body["images"] == ["https://upload.wikimedia.org/img1.jpg"]
    assert len(body["events"]) == 2
    assert body["events"][0]["locations"] == ["Sarajevo"]
    assert body["events"][1]["related_to"] == "Assassination of Archduke Franz Ferdinand"
    assert body["events"][0]["sources"] == ["Wikipedia"]


def test_query_endpoint_empty_results():
    with patch(
        "app.main.wiki_retriever.fetch_historical_data",
        return_value={"events": [], "summary": "", "thumbnail": None},
    ):
        resp = client.post("/api/v1/query", json={"query": "xyznonexistenttopic123"})

    assert resp.status_code == 200
    body = resp.json()
    assert body["events"] == []
    assert body["images"] == []


def test_query_endpoint_validation_error():
    resp = client.post("/api/v1/query", json={})
    assert resp.status_code == 422


def test_query_endpoint_internal_error_returns_500():
    with patch(
        "app.main.wiki_retriever.fetch_historical_data",
        side_effect=RuntimeError("Upstream timeout"),
    ):
        resp = client.post("/api/v1/query", json={"query": "French Revolution"})

    assert resp.status_code == 500
    assert "Upstream timeout" in resp.json()["detail"]


# =====================================================================
# /api/v1/extract Endpoint Tests
# =====================================================================
def test_extract_endpoint_success():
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
    body = resp.json()
    assert len(body["events"]) == 1
    assert body["events"][0]["date_normalized"] == "1776-01-01"


def test_extract_endpoint_validation_error_and_failure():
    assert client.post("/api/v1/extract", json={}).status_code == 422

    with patch(
        "app.services.pipeline.MasterPipeline.process_document",
        side_effect=ValueError("Pipeline failure"),
    ):
        resp = client.post("/api/v1/extract", json={"text": "Some text"})
    assert resp.status_code == 500
    assert "Pipeline failure" in resp.json()["detail"]

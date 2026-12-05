import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.confidence import ConfidenceScorer
from app.services.embeddings import ModelStore
from app.services.extractor import TimelineExtractor
from app.services.pipeline import MasterPipeline
from app.services.temporal import TemporalReasoner


# =====================================================================
# TemporalReasoner Tests
# =====================================================================
def test_temporal_reasoner_centuries_and_epochs():
    with patch("app.services.temporal.SentenceTransformer", None):
        reasoner = TemporalReasoner()

    early = reasoner.resolve_date("early 19th century")
    assert early["start"] == "1800-01-01"
    assert early["end"] == "1833-12-31"

    mid = reasoner.resolve_date("mid 20th century")
    assert mid["start"] == "1934-01-01"
    assert mid["end"] == "1966-12-31"

    late = reasoner.resolve_date("late 18th century")
    assert late["start"] == "1767-01-01"
    assert late["end"] == "1799-12-31"

    mughal = reasoner.resolve_date("during Mughal rule")
    assert mughal["type"] == "epoch_span"
    assert mughal["start"] == "1526-04-20"
    assert mughal["end"] == "1857-09-21"

    assert reasoner.resolve_date("some unknown timeframe") is None


# =====================================================================
# ConfidenceScorer Tests
# =====================================================================
def test_confidence_scorer_weights_and_conflict_penalty():
    scorer = ConfidenceScorer()

    high = scorer._calculate_confidence({
        "ner_confidence": 0.95,
        "sources": ["Wiki", "Britannica", "Archive", "Library"],
        "is_absolute_date": True,
        "conflict_flag": False,
    })
    assert high["confidence_metrics"]["overall_score"] >= 0.85
    assert high["confidence_metrics"]["interpretation"] == "High Verification"

    conflicted = scorer._calculate_confidence({
        "ner_confidence": 0.4,
        "sources": ["Single"],
        "is_absolute_date": False,
        "conflict_flag": True,
    })
    assert conflicted["confidence_metrics"]["overall_score"] < 0.65
    assert "Low Verification" in conflicted["confidence_metrics"]["interpretation"]


# =====================================================================
# TimelineExtractor & ModelStore Fallback Tests
# =====================================================================
def test_timeline_extractor_regex_fallback_and_context_db():
    extractor = TimelineExtractor()
    events = extractor._extract_with_regex(
        "In 1776, George Washington crossed the Delaware River."
    )
    assert len(events) == 1
    assert events[0]["date"] == "1776-01-01"
    assert "American Revolution" in events[0]["related_context"]


def test_model_store_singleton_and_zero_vector_fallback():
    s1 = ModelStore()
    s2 = ModelStore()
    assert s1 is s2

    if not s1.is_available:
        vecs = s1.get_embedding(["hello", "world"])
        assert vecs.shape == (2, s1.encoder_dimension)
        assert vecs.sum() == 0.0


# =====================================================================
# MasterPipeline End-to-End Test (with fallback mode)
# =====================================================================
def test_master_pipeline_process_document_end_to_end():
    with patch("app.services.temporal.SentenceTransformer", None):
        pipeline = MasterPipeline()
        pipeline._loaded = True
        pipeline.extractor.model = None
        pipeline.extractor.tokenizer = None

        with patch("app.services.pipeline.model_store.get_embedding", return_value=__import__("numpy").zeros((1, 384))):
            events = pipeline.process_document(
                "In 1776, George Washington crossed the Delaware River."
            )

    assert len(events) == 1
    assert events[0].date_normalized == "1776-01-01"
    assert events[0].confidence is not None
    assert 0.0 <= events[0].confidence.overall_score <= 1.0


def test_legacy_t5_extractor_and_temporal_semantic_anchoring_mocked():
    import numpy as np
    from unittest.mock import MagicMock

    extractor = TimelineExtractor()
    mock_tok = MagicMock()
    mock_tok.return_value = {"input_ids": [[1, 2]]}
    mock_tok.decode = MagicMock(
        side_effect=[
            '```json\n{"date": "1789-07-14", "description": "Storming of Bastille", "actor": "Parisians", "location": "Paris", "significance_score": 9}\n```',
            "not valid json",
        ]
    )
    mock_model = MagicMock()
    mock_model.generate = MagicMock(return_value=[[10, 20]])
    extractor.tokenizer = mock_tok
    extractor.model = mock_model

    parsed = extractor.process_text("On July 14, 1789, Parisians stormed the Bastille.")
    assert len(parsed) == 1
    assert parsed[0]["date"] == "1789-07-14"

    fallback = extractor.process_text("In 1945, World War II ended.")
    assert len(fallback) == 1
    assert fallback[0]["date"] == "1945-01-01"

    # TemporalReasoner Stage 3 relative semantic anchoring with mock encoder
    reasoner = TemporalReasoner()
    mock_encoder = MagicMock()
    mock_encoder.encode = MagicMock(side_effect=[np.array([[1.0, 0.0]]), np.array([[1.0, 0.0]])])
    reasoner.encoder = mock_encoder
    mock_util = MagicMock()
    mock_util.cos_sim = MagicMock(return_value=[[0.92]])

    with patch("app.services.temporal.util", mock_util):
        anchored = reasoner.resolve_date(
            "after the revolution",
            global_knowledge_graph=[{"description": "French Revolution", "date_normalized": "1789-05-05"}],
        )
    assert anchored is not None
    assert anchored["type"] == "relative_semantic_bound"
    assert anchored["anchor_date"] == "1789-05-05"

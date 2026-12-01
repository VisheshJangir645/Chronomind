"""Backup-proof tests verifying accuracy and pipeline metrics against benchmark fixtures."""

import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = ROOT_DIR / "timeline_backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.dataset_ingestor import DatasetIngestor
from app.services.date_normalizer import date_sort_key, normalize_date_string
from app.services.embeddings import model_store
from app.services.pipeline import MasterPipeline
from app.services.temporal import TemporalReasoner
from app.services.wiki_retriever import WikiRetriever

FIXTURES_PATH = ROOT_DIR / "metrics" / "fixtures" / "benchmark_cases.json"
SNAPSHOT_PATH = ROOT_DIR / "metrics" / "metrics_snapshot.json"


def _load():
    fixtures = json.loads(FIXTURES_PATH.read_text(encoding="utf-8"))
    snap = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    return fixtures, snap["accuracy_and_pipelines"]


def test_date_normalizer_metrics_match_snapshot():
    fixtures, acc = _load()
    cases = fixtures["date_normalization_cases"]

    exact = 0
    parseable_total = 0
    parseable_exact = 0
    rel_total = 0
    rel_resolved = 0

    for c in cases:
        iso, year = normalize_date_string(c["input"])
        matched = iso == c["expected_iso"] and year == c["expected_year"]
        if matched:
            exact += 1
        if c["category"] not in ("relative_unresolved", "empty_or_unknown"):
            parseable_total += 1
            if matched:
                parseable_exact += 1
        if c["category"] == "relative_unresolved":
            rel_total += 1
            if iso != "Unknown":
                rel_resolved += 1

    dn = acc["date_normalizer"]
    assert dn["total_cases"] == len(cases)
    assert dn["exact_matches"] == exact
    assert dn["overall_accuracy_pct"] == round((exact / len(cases)) * 100, 1)
    assert dn["parseable_accuracy_pct"] == round((parseable_exact / parseable_total) * 100, 1)
    assert dn["relative_date_resolution_pct"] == round((rel_resolved / rel_total) * 100, 1)
    assert dn["bce_ce_chronological_sort_correct"] is True


def test_temporal_reasoner_metrics_match_snapshot():
    fixtures, acc = _load()
    reasoner = TemporalReasoner()
    cases = fixtures["temporal_reasoner_cases"]

    matched = 0
    for c in cases:
        res = reasoner.resolve_date(c["input"])
        if c["expected_type"] is None:
            if res is None:
                matched += 1
        elif res and res.get("type") == c["expected_type"] and res.get("start") == c["expected_start"]:
            matched += 1

    tr = acc["temporal_reasoner"]
    assert tr["total_cases"] == len(cases)
    assert tr["exact_matches"] == matched
    assert tr["accuracy_pct"] == round((matched / len(cases)) * 100, 1)
    assert tr["semantic_anchor_model_loaded"] is (reasoner.encoder is not None)


def test_wiki_retriever_noise_and_extraction_metrics_match_snapshot():
    fixtures, acc = _load()
    retriever = WikiRetriever()

    noise_cases = fixtures["wiki_retriever_noise_lines"]
    cleaned = set(retriever._stage_clean("\n".join(c["line"] for c in noise_cases)))
    tp = sum(1 for c in noise_cases if c["should_keep"] and c["line"] in cleaned)
    tn = sum(1 for c in noise_cases if not c["should_keep"] and c["line"] not in cleaned)
    fp = sum(1 for c in noise_cases if not c["should_keep"] and c["line"] in cleaned)
    fn = sum(1 for c in noise_cases if c["should_keep"] and c["line"] not in cleaned)

    nr = acc["wiki_retriever"]["noise_rejection"]
    assert nr["true_positives"] == tp
    assert nr["true_negatives"] == tn
    assert nr["false_positives"] == fp
    assert nr["false_negatives"] == fn

    total_exp = 0
    total_pred = 0
    total_hits = 0
    chrono_ok = 0
    total_causal = 0

    for p in fixtures["wiki_retriever_passages"]:
        paras = retriever._stage_clean(p["extract"])
        cands = retriever._stage_extract(paras)
        scored = retriever._stage_score(cands, p["query"], p["topic"])
        val = retriever._stage_validate(scored)
        enr = retriever._stage_enrich(val, paras)

        pred_years = {e["year_int"] for e in val}
        exp_years = set(p["expected_years"])
        total_exp += len(exp_years)
        total_pred += len(pred_years)
        total_hits += len(pred_years & exp_years)

        dates = [e["date"] for e in enr]
        if dates == sorted(dates, key=date_sort_key):
            chrono_ok += 1
        total_causal += sum(1 for e in enr if e.get("related_to"))

    precision = total_hits / total_pred
    recall = total_hits / total_exp
    f1 = 2 * precision * recall / (precision + recall)

    eb = acc["wiki_retriever"]["extraction_benchmark"]
    assert eb["year_precision"] == round(precision, 4)
    assert eb["year_recall"] == round(recall, 4)
    assert eb["year_f1"] == round(f1, 4)
    assert eb["chronological_order_accuracy_pct"] == round((chrono_ok / len(fixtures["wiki_retriever_passages"])) * 100, 1)
    assert eb["total_causal_links_detected"] == total_causal


def test_dataset_ingestor_and_legacy_pipeline_metrics_match_snapshot():
    fixtures, acc = _load()
    ingestor = DatasetIngestor()
    csv_payload = (
        "date,title,description,people,locations\n"
        "44 BCE,Assassination of Caesar,Julius Caesar assassinated in Rome,Julius Caesar;Brutus,Rome\n"
        "44 BCE,Assassination of Caesar,Duplicate row,Julius Caesar;Brutus,Rome\n"
        "1776-07-04,Declaration of Independence,Continental Congress declared independence,Thomas Jefferson,Philadelphia\n"
        "1945-09-02,End of WWII,Japan formally surrendered,Douglas MacArthur,Tokyo Bay\n"
    ).encode("utf-8")
    events_data, facets = ingestor.ingest(csv_payload, "history.csv")
    _, total_filtered = ingestor.filter_and_paginate(events_data, start_year=1700, end_year=1950)

    di = acc["dataset_ingestor"]
    assert di["deduplication_output_events"] == len(events_data) == 3
    assert di["facets_min_year"] == facets.min_year == -44
    assert di["facets_max_year"] == facets.max_year == 1945
    assert di["filtered_1700_1950_count"] == total_filtered == 2

    agnostic_csv = (
        "event_ts,headline_text,summary_body,org_unit\n"
        "1969-07-20,Apollo 11 Moon Landing,Neil Armstrong walked on the Moon,NASA\n"
        "1989-11-09,Fall of Berlin Wall,Berlin Wall opened in Germany,East Germany\n"
    ).encode("utf-8")
    agnostic_events, agnostic_facets = ingestor.ingest(agnostic_csv, "db_export.csv")
    assert di["schema_agnostic_export_events"] == len(agnostic_events) == 2
    assert di["schema_agnostic_min_year"] == agnostic_facets.min_year
    assert di["schema_agnostic_max_year"] == agnostic_facets.max_year

    pipeline = MasterPipeline()
    legacy_events = pipeline.process_document(fixtures["legacy_pipeline_text"])
    emb = model_store.get_embedding(["test"])

    lp = acc["legacy_pipeline"]
    assert lp["ml_t5_active"] is (pipeline.extractor.model is not None)
    assert lp["sbert_active"] is model_store.is_available
    assert lp["events_extracted"] == len(legacy_events)
    assert lp["embedding_dimension"] == int(emb.shape[1])
    assert lp["embedding_is_zero_vector"] is bool((emb == 0).all())


def test_multi_source_aggregator_metrics_match_snapshot():
    import asyncio
    from unittest.mock import AsyncMock

    from app.services.source_aggregator import SourceAggregator
    from app.services.sources.base import SourceEvent, SourceResult

    fixtures, acc = _load()
    agg = SourceAggregator()
    ms_candidates = [SourceEvent(**item) for item in fixtures["multi_source_corroboration_cases"]]
    merged = agg._corroborate_and_merge(ms_candidates, scholarly_notes=[])

    corroborated = sum(1 for ev in merged if len(ev.sources) > 1)
    conflicts = sum(1 for ev in merged if ev.conflict_flag)
    causal_links = sum(1 for ev in merged if ev.related_to)

    async def _ft_check():
        ft_agg = SourceAggregator()
        ft_agg.providers["wikipedia"].fetch = AsyncMock(side_effect=RuntimeError("Simulated Wikipedia 503"))
        ft_agg.providers["wikidata"].fetch = AsyncMock(
            return_value=SourceResult(source_name="Wikidata", topic="Test", events=[ms_candidates[1]])
        )
        ft_agg.providers["loc"].fetch = AsyncMock(return_value=SourceResult(source_name="Library of Congress"))
        ft_agg.providers["openalex"].fetch = AsyncMock(return_value=SourceResult(source_name="OpenAlex"))
        res = await ft_agg.fetch_aggregated_timeline("Test")
        await ft_agg.close()
        return len(res["events"])

    surviving = asyncio.run(_ft_check())

    ms = acc["multi_source_aggregator"]
    assert ms["provider_count"] == len(agg.providers) == 4
    assert ms["input_candidates"] == len(ms_candidates) == 5
    assert ms["merged_events"] == len(merged) == 3
    assert ms["corroborated_events"] == corroborated == 2
    assert ms["conflicts_detected"] == conflicts == 1
    assert ms["post_merge_causal_links"] == causal_links == 1
    assert ms["corroborated_mean_confidence"] > ms["single_source_mean_confidence"]
    assert ms["corroborated_mean_confidence"] > ms["conflicted_mean_confidence"]
    assert ms["fault_tolerance_surviving_events_on_provider_error"] == surviving == 1

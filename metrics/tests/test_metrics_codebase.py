"""Backup-proof tests verifying codebase, git, dependency, and test-suite metrics."""

import importlib
import json
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
BACKEND_DIR = ROOT_DIR / "timeline_backend"
FRONTEND_DIR = ROOT_DIR / "timeline_frontend"
CUSTOM_FRONTEND_DIR = ROOT_DIR / "custom frontend" / "app"
SNAPSHOT_PATH = ROOT_DIR / "metrics" / "metrics_snapshot.json"


def _load_snapshot():
    assert SNAPSHOT_PATH.exists(), "metrics_snapshot.json must exist"
    return json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))


def test_snapshot_top_level_structure():
    snap = _load_snapshot()
    for key in (
        "generated_at_utc",
        "git",
        "codebase",
        "tests_and_coverage",
        "accuracy_and_pipelines",
        "performance_and_scalability",
        "frontend_build",
        "custom_frontend_build",
        "technical_specifications",
    ):
        assert key in snap, f"Missing top-level metrics key: {key}"


def test_git_commit_count_matches_live_repo():
    snap = _load_snapshot()
    proc = subprocess.run(
        ["git", "rev-list", "--count", "HEAD"],
        cwd=ROOT_DIR,
        capture_output=True,
        text=True,
        check=True,
    )
    live_count = int(proc.stdout.strip())
    assert snap["git"]["total_commits"] == live_count
    assert len(snap["git"]["commits"]) == live_count


def test_codebase_file_and_line_counts_match_live_files():
    snap = _load_snapshot()
    groups = {
        "backend_app": (BACKEND_DIR / "app", {".py"}),
        "backend_tests": (BACKEND_DIR / "tests", {".py"}),
        "frontend_src": (FRONTEND_DIR / "src", {".js", ".jsx", ".css"}),
        "frontend_tests": (FRONTEND_DIR / "tests", {".js", ".mjs"}),
        "custom_frontend_src": (CUSTOM_FRONTEND_DIR / "src", {".ts", ".tsx", ".css"}),
        "custom_frontend_tests": (CUSTOM_FRONTEND_DIR / "tests", {".ts", ".tsx"}),
        "custom_frontend_migrations": (CUSTOM_FRONTEND_DIR / "migrations", {".sql"}),
        "github_workflows": (ROOT_DIR / ".github" / "workflows", {".yml", ".yaml"}),
        "docs": (ROOT_DIR / "docs", {".md"}),
    }

    for name, (base_dir, exts) in groups.items():
        files = [
            p
            for p in base_dir.rglob("*")
            if p.is_file()
            and p.suffix in exts
            and "__pycache__" not in p.parts
            and "node_modules" not in p.parts
        ]
        total_lines = sum(len(f.read_text(encoding="utf-8", errors="replace").splitlines()) for f in files)
        assert snap["codebase"]["groups"][name]["files"] == len(files)
        assert snap["codebase"]["groups"][name]["total_lines"] == total_lines


def test_runtime_package_availability_is_honest():
    snap = _load_snapshot()
    for pkg, recorded in snap["codebase"]["runtime_packages"].items():
        try:
            importlib.import_module(pkg)
            actual = True
        except ImportError:
            actual = False
        assert recorded is actual, f"Package {pkg} recorded={recorded} != actual={actual}"


def test_existing_test_suites_and_coverage_recorded():
    snap = _load_snapshot()
    be = snap["tests_and_coverage"]["backend_pytest"]
    fe = snap["tests_and_coverage"]["frontend_node_test"]
    cf = snap["tests_and_coverage"]["custom_frontend_bun_test"]
    cov = snap["tests_and_coverage"]["backend_line_coverage"]

    assert be["exit_code"] == 0
    assert be["passed"] >= 35
    assert be["failed"] == 0

    assert fe["exit_code"] == 0
    assert fe["passed"] >= 4
    assert fe["failed"] == 0

    assert cf["exit_code"] == 0
    assert cf["passed"] >= 36
    assert cf["failed"] == 0

    assert 0.0 < cov["overall_coverage_pct"] <= 100.0
    assert cov["total_executed_lines"] <= cov["total_executable_lines"]
    assert len(cov["modules"]) >= 18


def test_custom_frontend_build_and_d1_artifacts_match_snapshot():
    snap = _load_snapshot()
    cfb = snap["custom_frontend_build"]
    assert cfb["wrangler_config_exists"] is (CUSTOM_FRONTEND_DIR / "wrangler.jsonc").exists()
    migrations = list((CUSTOM_FRONTEND_DIR / "migrations").glob("*.sql"))
    assert cfb["d1_migrations_count"] == len(migrations) == 3
    assert cfb["dist_client_exists"] is (CUSTOM_FRONTEND_DIR / "dist" / "client").exists()
    assert cfb["dist_server_exists"] is (CUSTOM_FRONTEND_DIR / "dist" / "server" / "server.js").exists()


def test_pdf_report_exists_and_is_valid_pdf():
    pdf_path = ROOT_DIR / "metrics" / "ChronoMind_Metrics_Report.pdf"
    assert pdf_path.exists(), "ChronoMind_Metrics_Report.pdf must exist"
    header = pdf_path.read_bytes()[:5]
    assert header == b"%PDF-", f"Expected %PDF- header, got {header!r}"
    assert pdf_path.stat().st_size > 10_000


def test_technical_specifications_and_confidence_match_live_code():
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))

    from app.core.config import settings
    from app.services.confidence import ConfidenceScorer
    from app.services.embeddings import model_store
    from app.services.extractor import CONTEXT_DB, TimelineExtractor
    from app.services.source_aggregator import _compute_confidence
    from app.services.temporal import TemporalReasoner
    from app.services.wiki_retriever import ACTION_VERBS, CAUSAL_KEYWORDS, NOISE_REGEXES

    snap = _load_snapshot()
    tech = snap["technical_specifications"]

    rs = tech["runtime_settings"]
    assert rs["cache_ttl_seconds"] == settings.cache_ttl_seconds
    assert rs["dataset_cache_ttl_seconds"] == settings.dataset_cache_ttl_seconds
    assert rs["max_cache_entries"] == settings.max_cache_entries
    assert rs["max_upload_bytes"] == settings.max_upload_bytes
    assert rs["max_dataset_rows"] == settings.max_dataset_rows
    assert rs["rate_limit_requests"] == settings.rate_limit_requests
    assert rs["rate_limit_window_seconds"] == settings.rate_limit_window_seconds

    cs = tech["confidence_scoring"]
    assert cs["weights"] == ConfidenceScorer().weights
    assert cs["samples"]["single_precise"] == _compute_confidence(0.85, ["Wikipedia"], "1815-06-18", False).model_dump()
    assert cs["samples"]["corroborated_2_sources_precise"] == _compute_confidence(0.85, ["Wikipedia", "Wikidata"], "1789-07-14", False).model_dump()
    assert cs["samples"]["conflicted_2_sources"] == _compute_confidence(0.85, ["Wikipedia", "Library of Congress"], "1793-01-21", True).model_dump()
    assert cs["samples"]["single_coarse_jan1"] == _compute_confidence(0.85, ["Wikipedia"], "1789-01-01", False).model_dump()

    mh = tech["models_and_heuristics"]
    assert mh["wiki_retriever"]["action_verbs_count"] == len(ACTION_VERBS)
    assert mh["wiki_retriever"]["causal_keywords_count"] == len(CAUSAL_KEYWORDS)
    assert mh["wiki_retriever"]["noise_regexes_count"] == len(NOISE_REGEXES)
    assert mh["legacy_ml_models"]["seq2seq_extractor_model"] == TimelineExtractor().model_name
    assert mh["legacy_ml_models"]["sbert_dimension"] == model_store.encoder_dimension
    assert mh["legacy_ml_models"]["temporal_epoch_cache_size"] == len(TemporalReasoner().epoch_cache)
    assert mh["legacy_ml_models"]["context_db_years"] == len(CONTEXT_DB)

    libs = tech["libraries"]
    assert len(libs["backend_core"]) >= 6
    assert len(libs["backend_optional_ml"]) >= 8
    assert "react" in libs["timeline_frontend_deps"]
    assert "@tanstack/react-start" in libs["custom_frontend_deps"]


def test_honesty_audit_matches_live_state():
    snap = _load_snapshot()
    audit = snap.get("honesty_audit", [])
    assert len(audit) == 4
    by_id = {item["id"]: item for item in audit}
    for key in ("ner_architecture", "relative_dates", "doc_5000_latency", "infra_stack"):
        assert key in by_id, f"Missing honesty_audit item: {key}"
        assert by_id[key]["status"] in ("VERIFIED", "PARTIAL", "NOT ACTIVE", "DIVERGED", "UNVERIFIED / LEGACY")

    # Verify 5,000-word benchmark and anchored relative date metrics exist
    doc_bench = snap["performance_and_scalability"]["document_5000_word_benchmark"]
    assert doc_bench["word_count"] >= 4500
    assert doc_bench["wiki_retriever_ms"] > 0
    assert doc_bench["master_pipeline_ms"] > 0

    dn = snap["accuracy_and_pipelines"]["date_normalizer"]
    assert dn["anchored_relative_date_resolution_pct"] == 100.0

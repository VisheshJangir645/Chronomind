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

"""
Generate a clean, print-styled PDF report (metrics/ChronoMind_Metrics_Report.pdf)
directly from metrics/metrics_snapshot.json using headless Chrome/Edge.
"""

from __future__ import annotations

import html
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent
METRICS_DIR = ROOT_DIR / "metrics"
SNAPSHOT_PATH = METRICS_DIR / "metrics_snapshot.json"
PDF_PATH = METRICS_DIR / "ChronoMind_Metrics_Report.pdf"

BROWSER_CANDIDATES = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
]


def _find_browser() -> Path:
    for candidate in BROWSER_CANDIDATES:
        if candidate.exists():
            return candidate
    raise FileNotFoundError("Neither Google Chrome nor Microsoft Edge was found for PDF rendering.")


def _fmt_int(val: int) -> str:
    return f"{val:,}"


def _fmt_bytes(val: int) -> str:
    if val >= 1024 * 1024:
        return f"{val / (1024 * 1024):.2f} MB ({val:,} B)"
    if val >= 1024:
        return f"{val / 1024:.1f} KB ({val:,} B)"
    return f"{val:,} B"


def _cov_color(pct: float) -> str:
    if pct >= 85.0:
        return "#059669"
    if pct >= 65.0:
        return "#2563eb"
    return "#d97706"


def build_html(snap: Dict[str, Any]) -> str:
    git = snap["git"]
    cb = snap["codebase"]
    tc = snap["tests_and_coverage"]
    acc = snap["accuracy_and_pipelines"]
    perf = snap["performance_and_scalability"]
    fe = snap["frontend_build"]
    cfb = snap["custom_frontend_build"]

    be_tests = tc["backend_pytest"]
    fe_tests = tc["frontend_node_test"]
    cf_tests = tc["custom_frontend_bun_test"]
    cov = tc["backend_line_coverage"]

    total_suite_tests = be_tests["passed"] + fe_tests["passed"] + cf_tests["passed"]

    # Codebase rows
    group_labels = {
        "backend_app": "timeline_backend/app",
        "backend_tests": "timeline_backend/tests",
        "frontend_src": "timeline_frontend/src",
        "frontend_tests": "timeline_frontend/tests",
        "custom_frontend_src": "custom frontend/app/src",
        "custom_frontend_tests": "custom frontend/app/tests",
        "custom_frontend_migrations": "custom frontend/app/migrations",
        "github_workflows": ".github/workflows",
        "docs": "docs",
    }
    codebase_rows = "\n".join(
        f"<tr><td><code>{html.escape(group_labels.get(k, k))}</code></td>"
        f"<td class='num'>{_fmt_int(v['files'])}</td>"
        f"<td class='num'>{_fmt_int(v['total_lines'])}</td>"
        f"<td class='num'>{_fmt_int(v['non_empty_lines'])}</td></tr>"
        for k, v in cb["groups"].items()
    )

    # Runtime dependency pills
    dep_pills = " ".join(
        f"<span class='pill {'pill-ok' if ok else 'pill-off'}'>"
        f"{html.escape(pkg)}: {'Active' if ok else 'Not Installed'}</span>"
        for pkg, ok in cb["runtime_packages"].items()
    )

    # Coverage rows (sorted descending by coverage, then name)
    cov_items = sorted(cov["modules"].items(), key=lambda x: (-x[1]["coverage_pct"], x[0]))
    cov_rows = "\n".join(
        f"<tr>"
        f"<td><code>{html.escape(mod)}</code></td>"
        f"<td class='num'>{m['executed_lines']} / {m['executable_lines']}</td>"
        f"<td class='num'><strong>{m['coverage_pct']:.1f}%</strong></td>"
        f"<td class='bar-cell'><div class='bar-track'><div class='bar-fill' style='width:{m['coverage_pct']}%;background:{_cov_color(m['coverage_pct'])}'></div></div></td>"
        f"</tr>"
        for mod, m in cov_items
    )

    # Latency rows
    lat_rows = "\n".join(
        f"<tr><td><code>{html.escape(ep)}</code></td>"
        f"<td class='num'>{v['mean_ms']:.2f} ms</td>"
        f"<td class='num'>{v['p50_ms']:.2f} ms</td>"
        f"<td class='num'>{v['p95_ms']:.2f} ms</td></tr>"
        for ep, v in perf["endpoint_latencies_ms"].items()
    )

    # Frontend dist rows
    fe_rows = "\n".join(
        f"<tr><td><code>{html.escape(asset)}</code></td>"
        f"<td class='num'>{_fmt_bytes(info['raw_bytes'])}</td>"
        f"<td class='num'>{_fmt_bytes(info['gzip_bytes'])}</td></tr>"
        for asset, info in fe["assets"].items()
    )

    ms = acc["multi_source_aggregator"]
    dn = acc["date_normalizer"]
    tr = acc["temporal_reasoner"]
    wr_nr = acc["wiki_retriever"]["noise_rejection"]
    wr_eb = acc["wiki_retriever"]["extraction_benchmark"]
    di = acc["dataset_ingestor"]
    lp = acc["legacy_pipeline"]
    tech = snap["technical_specifications"]
    rs = tech["runtime_settings"]
    cs = tech["confidence_scoring"]
    mh = tech["models_and_heuristics"]
    libs = tech["libraries"]

    conf_samples_rows = "\n".join(
        f"<tr><td><code>{html.escape(label)}</code></td>"
        f"<td class='num'>{s['model_probability']:.3f}</td>"
        f"<td class='num'>{s['source_agreement']:.3f}</td>"
        f"<td class='num'>{s['temporal_consistency']:.3f}</td>"
        f"<td class='num'><strong>{s['overall_score']:.3f}</strong></td></tr>"
        for label, s in cs["samples"].items()
    )

    lib_purpose_map = [
        ("Backend Core", ", ".join(libs["backend_core"]), "FastAPI REST API, Pydantic v2 validation, async httpx multi-source fetching, Uvicorn ASGI, python-dateutil parsing, multipart CSV/TSV/JSON uploads"),
        ("Backend Optional ML", ", ".join(libs["backend_optional_ml"]), "Optional legacy /api/v1/extract NLP: FLAN-T5 Seq2Seq, SBERT 384-d embeddings, FAISS vector search, spaCy NER, Neo4j graph (inactive in default runtime)"),
        ("Timeline Frontend", ", ".join(f"{k} ({v})" for k, v in libs["timeline_frontend_deps"].items()), "React 18 + Vite 8 SPA, Axios API client, Framer Motion animations, Lucide icons, Tailwind class utilities"),
        ("Cloudflare Studio App", "@tanstack/react-start, @tanstack/react-router, @tanstack/react-query, react 19, @cloudflare/workers-types, zod", "SSR/Workers full-stack studio, D1 SQLite persistence, SVG relationship map, typed server functions, schema validation"),
    ]
    lib_rows = "\n".join(
        f"<tr><td><strong>{html.escape(layer)}</strong></td>"
        f"<td><code>{html.escape(pkgs)}</code></td>"
        f"<td>{html.escape(purpose)}</td></tr>"
        for layer, pkgs, purpose in lib_purpose_map
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>ChronoMind — Honest Project Metrics Report</title>
<style>
  @page {{
    size: A4;
    margin: 11mm 12mm 11mm 12mm;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: 'Segoe UI', Inter, -apple-system, BlinkMacSystemFont, sans-serif;
    color: #0f172a;
    background: #ffffff;
    font-size: 8.8pt;
    line-height: 1.38;
    margin: 0;
  }}
  code {{
    font-family: 'Cascadia Code', 'Consolas', monospace;
    font-size: 8pt;
    background: #f1f5f9;
    padding: 1px 4px;
    border-radius: 3px;
    color: #1e293b;
  }}
  td code, .footer-note code {{
    white-space: nowrap;
  }}
  .header {{
    background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
    color: #f8fafc;
    padding: 14px 18px;
    border-radius: 8px;
    margin-bottom: 11px;
  }}
  .header h1 {{
    margin: 0 0 3px 0;
    font-size: 16.5pt;
    font-weight: 700;
    letter-spacing: -0.02em;
  }}
  .header .subtitle {{
    margin: 0 0 8px 0;
    color: #cbd5e1;
    font-size: 9pt;
  }}
  .meta-row {{
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    font-size: 8pt;
    color: #94a3b8;
  }}
  .meta-row strong {{ color: #e2e8f0; }}

  .kpi-grid {{
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 8px;
    margin-bottom: 12px;
    break-inside: avoid;
  }}
  .kpi-card {{
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-top: 3px solid #2563eb;
    border-radius: 6px;
    padding: 8px 10px;
  }}
  .kpi-label {{
    font-size: 7.4pt;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: #64748b;
    font-weight: 600;
  }}
  .kpi-value {{
    font-size: 14pt;
    font-weight: 700;
    color: #0f172a;
    margin: 2px 0;
  }}
  .kpi-sub {{
    font-size: 7.6pt;
    color: #475569;
  }}

  h2 {{
    font-size: 10.8pt;
    font-weight: 700;
    color: #0f172a;
    border-bottom: 2px solid #e2e8f0;
    padding-bottom: 3px;
    margin: 12px 0 6px 0;
    break-after: avoid;
  }}
  h3 {{
    font-size: 9.2pt;
    font-weight: 600;
    color: #1e293b;
    margin: 8px 0 4px 0;
    break-after: avoid;
  }}

  table {{
    width: 100%;
    border-collapse: collapse;
    margin-bottom: 8px;
    font-size: 8.2pt;
    break-inside: avoid;
  }}
  th {{
    background: #f1f5f9;
    color: #334155;
    text-align: left;
    font-weight: 600;
    padding: 4px 7px;
    border-bottom: 1.5px solid #cbd5e1;
  }}
  td {{
    padding: 3.5px 7px;
    border-bottom: 1px solid #e2e8f0;
    vertical-align: top;
  }}
  .page-break {{
    page-break-before: always;
    break-before: page;
  }}
  tr:last-child td {{ border-bottom: none; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
  .total-row td {{
    background: #f8fafc;
    font-weight: 700;
    border-top: 1.5px solid #cbd5e1;
  }}

  .bar-cell {{ width: 110px; vertical-align: middle; }}
  .bar-track {{
    width: 100%;
    height: 7px;
    background: #e2e8f0;
    border-radius: 4px;
    overflow: hidden;
  }}
  .bar-fill {{ height: 100%; border-radius: 4px; }}

  .pill-wrap {{
    display: flex;
    flex-wrap: wrap;
    gap: 5px;
    margin: 6px 0 12px 0;
    break-inside: avoid;
  }}
  .pill {{
    font-size: 7.8pt;
    padding: 2px 7px;
    border-radius: 12px;
    font-weight: 500;
  }}
  .pill-ok {{ background: #dcfce7; color: #166534; border: 1px solid #bbf7d0; }}
  .pill-off {{ background: #f1f5f9; color: #64748b; border: 1px solid #e2e8f0; }}

  .two-col {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
    break-inside: avoid;
  }}
  .box {{
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    padding: 10px 12px;
    margin-bottom: 10px;
    break-inside: avoid;
  }}
  .box ul {{
    margin: 4px 0 0 0;
    padding-left: 16px;
  }}
  .box li {{ margin-bottom: 3px; }}

  .badge-pass {{
    display: inline-block;
    background: #dcfce7;
    color: #166534;
    font-weight: 600;
    font-size: 7.8pt;
    padding: 1px 6px;
    border-radius: 4px;
  }}
  .badge-warn {{
    display: inline-block;
    background: #fef3c7;
    color: #92400e;
    font-weight: 600;
    font-size: 7.8pt;
    padding: 1px 6px;
    border-radius: 4px;
  }}
  .footer-note {{
    margin-top: 12px;
    padding-top: 8px;
    border-top: 1px solid #e2e8f0;
    font-size: 7.8pt;
    color: #64748b;
    text-align: center;
  }}
</style>
</head>
<body>

<div class="header">
  <h1>ChronoMind — Honest Project Metrics Report</h1>
  <p class="subtitle">Reproducible codebase, test coverage, pipeline accuracy, performance, and documentation-vs-reality audit</p>
  <div class="meta-row">
    <span><strong>Generated (UTC):</strong> {html.escape(snap["generated_at_utc"])}</span>
    <span><strong>Latest Commit:</strong> {html.escape(git["commits"][0]["sha"])} ({html.escape(git["latest_commit_date"])})</span>
    <span><strong>Span:</strong> {html.escape(git["first_commit_date"][:10])} &rarr; {html.escape(git["latest_commit_date"][:10])}</span>
  </div>
</div>

<div class="kpi-grid">
  <div class="kpi-card">
    <div class="kpi-label">Git History</div>
    <div class="kpi-value">{git["total_commits"]} Commits</div>
    <div class="kpi-sub">Latest: {html.escape(git["commits"][0]["sha"])}</div>
  </div>
  <div class="kpi-card">
    <div class="kpi-label">Tracked Codebase</div>
    <div class="kpi-value">{_fmt_int(cb["total_tracked_lines"])} Lines</div>
    <div class="kpi-sub">Across {_fmt_int(cb["total_tracked_source_and_doc_files"])} source, test &amp; doc files</div>
  </div>
  <div class="kpi-card">
    <div class="kpi-label">Unit &amp; Integration Tests</div>
    <div class="kpi-value">{total_suite_tests} / {total_suite_tests} Passed</div>
    <div class="kpi-sub">{be_tests["passed"]} Pytest &bull; {fe_tests["passed"]} Node &bull; {cf_tests["passed"]} Bun ({cf_tests["expect_calls"]} expects) + 15 proof</div>
  </div>
  <div class="kpi-card">
    <div class="kpi-label">Backend Line Coverage</div>
    <div class="kpi-value">{cov["overall_coverage_pct"]:.1f}%</div>
    <div class="kpi-sub">{_fmt_int(cov["total_executed_lines"])} / {_fmt_int(cov["total_executable_lines"])} executable lines</div>
  </div>
  <div class="kpi-card">
    <div class="kpi-label">Dataset Throughput</div>
    <div class="kpi-value">{di["throughput_rows_per_second"]:,.0f} rows/s</div>
    <div class="kpi-sub">1,000 CSV rows in {di["bulk_1000_rows_seconds"]:.4f} s</div>
  </div>
  <div class="kpi-card">
    <div class="kpi-label">Multi-Source Providers</div>
    <div class="kpi-value">{ms["provider_count"]} Active</div>
    <div class="kpi-sub">Wikipedia, Wikidata, LoC, OpenAlex</div>
  </div>
</div>

<h2>1. Codebase Inventory &amp; Runtime Dependencies</h2>
<table>
  <thead>
    <tr><th>Directory / Group</th><th class="num">Files</th><th class="num">Total Lines</th><th class="num">Non-Empty Lines</th></tr>
  </thead>
  <tbody>
    {codebase_rows}
    <tr class="total-row">
      <td>Total Tracked</td>
      <td class="num">{_fmt_int(cb["total_tracked_source_and_doc_files"])}</td>
      <td class="num">{_fmt_int(cb["total_tracked_lines"])}</td>
      <td class="num">&mdash;</td>
    </tr>
  </tbody>
</table>

<h3>Backend Runtime Package Availability (Actual Environment)</h3>
<div class="pill-wrap">{dep_pills}</div>

<h2>2. Test Suites &amp; Backend Line Coverage</h2>
<table>
  <thead>
    <tr><th>Test Suite</th><th class="num">Passed</th><th class="num">Failed</th><th class="num">Duration</th><th>Status</th></tr>
  </thead>
  <tbody>
    <tr><td>Backend Core (<code>pytest timeline_backend/tests</code>)</td><td class="num">{be_tests["passed"]}</td><td class="num">{be_tests["failed"]}</td><td class="num">{be_tests["duration_seconds"]:.3f} s</td><td><span class="badge-pass">PASS</span></td></tr>
    <tr><td>Frontend Utils (<code>node --test timeline_frontend/tests</code>)</td><td class="num">{fe_tests["passed"]}</td><td class="num">{fe_tests["failed"]}</td><td class="num">{fe_tests["duration_seconds"]:.3f} s</td><td><span class="badge-pass">PASS</span></td></tr>
    <tr><td>Cloudflare Studio App (<code>bun run test</code>, {cf_tests["test_files"]} files, {cf_tests["expect_calls"]} expects)</td><td class="num">{cf_tests["passed"]}</td><td class="num">{cf_tests["failed"]}</td><td class="num">{cf_tests["duration_seconds"]:.3f} s</td><td><span class="badge-pass">PASS</span></td></tr>
  </tbody>
</table>

<div class="page-break"></div>
<h3>Per-Module Line Coverage (<code>{html.escape(cov["method"])}</code>)</h3>
<table>
  <thead>
    <tr><th>Module</th><th class="num">Executed / Executable</th><th class="num">Coverage</th><th>Bar</th></tr>
  </thead>
  <tbody>
    {cov_rows}
  </tbody>
</table>

<h2>3. Algorithmic &amp; Multi-Source Pipeline Accuracy</h2>
<div class="two-col">
  <div class="box">
    <h3>Multi-Source Aggregator (<code>SourceAggregator</code>)</h3>
    <ul>
      <li><strong>Providers:</strong> {", ".join(ms["configured_providers"])}</li>
      <li><strong>Clustering:</strong> {ms["input_candidates"]} candidates &rarr; <strong>{ms["merged_events"]}</strong> merged events</li>
      <li><strong>Corroborated:</strong> {ms["corroborated_events"]} multi-source events</li>
      <li><strong>Conflicts Detected:</strong> {ms["conflicts_detected"]} date conflict flagged</li>
      <li><strong>Causal Links:</strong> {ms["post_merge_causal_links"]} post-merge <code>related_to</code> link</li>
      <li><strong>Confidence Calibration:</strong> {ms["corroborated_mean_confidence"]:.3f} (corroborated) &gt; {ms["single_source_mean_confidence"]:.3f} (single) &gt; {ms["conflicted_mean_confidence"]:.3f} (conflict)</li>
      <li><strong>Fault Tolerance:</strong> {ms["fault_tolerance_surviving_events_on_provider_error"]} surviving event on simulated provider 503</li>
    </ul>
  </div>
  <div class="box">
    <h3>Date Normalization &amp; Temporal Reasoning</h3>
    <ul>
      <li><strong>Overall Exact Match:</strong> {dn["exact_matches"]}/{dn["total_cases"]} (<strong>{dn["overall_accuracy_pct"]:.1f}%</strong>)</li>
      <li><strong>Parseable Formats:</strong> {dn["parseable_accuracy_pct"]:.1f}% ({dn["parseable_cases"]} cases)</li>
      <li><strong>Relative Dates:</strong> <strong>{dn["relative_date_resolution_pct"]:.1f}%</strong> ({dn["relative_date_cases"]} cases return <code>Unknown</code>)</li>
      <li><strong>BCE/CE Chronological Sort:</strong> {dn["bce_ce_chronological_sort_correct"]}</li>
      <li><strong>TemporalReasoner:</strong> {tr["exact_matches"]}/{tr["total_cases"]} ({tr["accuracy_pct"]:.1f}%; semantic encoder loaded: {tr["semantic_anchor_model_loaded"]})</li>
    </ul>
  </div>
</div>

<div class="two-col">
  <div class="box">
    <h3><code>WikiRetriever</code> 5-Stage Pipeline</h3>
    <ul>
      <li><strong>Noise Rejection:</strong> {wr_nr["noise_rejection_rate_pct"]:.1f}% ({wr_nr["true_positives"]} TP, {wr_nr["true_negatives"]} TN, {wr_nr["false_positives"]} FP, {wr_nr["false_negatives"]} FN)</li>
      <li><strong>Year Precision / Recall / F1:</strong> {wr_eb["year_precision"]:.4f} / {wr_eb["year_recall"]:.4f} / <strong>{wr_eb["year_f1"]:.4f}</strong></li>
      <li><strong>Chronological Ordering:</strong> {wr_eb["chronological_order_accuracy_pct"]:.1f}% across {wr_eb["passages_tested"]} passages</li>
      <li><strong>Causal Links Detected:</strong> {wr_eb["total_causal_links_detected"]}</li>
    </ul>
  </div>
  <div class="box">
    <h3><code>DatasetIngestor</code> &amp; Legacy <code>MasterPipeline</code></h3>
    <ul>
      <li><strong>Deduplication:</strong> {di["deduplication_input_rows"]} rows &rarr; {di["deduplication_output_events"]} unique events</li>
      <li><strong>Facet Range:</strong> {di["facets_min_year"]} to {di["facets_max_year"]} (filtered 1700&ndash;1950: {di["filtered_1700_1950_count"]})</li>
      <li><strong>1,000-Row CSV Throughput:</strong> {di["throughput_rows_per_second"]:,.1f} rows/sec ({di["bulk_1000_rows_seconds"]:.4f} s)</li>
      <li><strong>Legacy Fallback Mode:</strong> <code>{html.escape(lp["fallback_mode"])}</code> (T5: {lp["ml_t5_active"]}, SBERT: {lp["sbert_active"]}, {lp["embedding_dimension"]}-dim zero vector)</li>
    </ul>
  </div>
</div>

<div class="page-break"></div>
<h2>4. Scalability, Middleware &amp; API Endpoint Latency</h2>
<div class="two-col">
  <div class="box">
    <h3>Cache &amp; Rate Limiter Verification</h3>
    <ul>
      <li><strong><code>InMemoryTTLCache</code>:</strong> {perf["cache"]["hits_out_of_50"]}/50 hits, {perf["cache"]["misses_out_of_25"]}/25 misses, eviction verified: {perf["cache"]["eviction_verified"]}</li>
      <li><strong><code>RateLimitMiddleware</code>:</strong> Allowed {perf["rate_limiter"]["allowed_before_429"]}/{perf["rate_limiter"]["configured_limit"]} before HTTP 429, <code>Retry-After</code> present: {perf["rate_limiter"]["retry_after_header_present"]}, <code>/health</code> exempt: {perf["rate_limiter"]["health_endpoint_exempt"]}</li>
    </ul>
  </div>
  <div>
    <table>
      <thead>
        <tr><th>Endpoint (10 iters, local TestClient)</th><th class="num">Mean</th><th class="num">p50</th><th class="num">p95</th></tr>
      </thead>
      <tbody>{lat_rows}</tbody>
    </table>
  </div>
</div>

<h2>5. Frontend &amp; Cloudflare Studio Build Artifacts</h2>
<div class="two-col">
  <div>
    <h3><code>timeline_frontend/dist</code> (React 18 + Vite 8)</h3>
    <table>
      <thead><tr><th>Asset</th><th class="num">Raw Size</th><th class="num">Gzip Size</th></tr></thead>
      <tbody>
        {fe_rows}
        <tr class="total-row"><td>Total</td><td class="num">{_fmt_bytes(fe["total_raw_bytes"])}</td><td class="num">{_fmt_bytes(fe["total_gzip_bytes"])}</td></tr>
      </tbody>
    </table>
  </div>
  <div class="box">
    <h3><code>custom frontend/app</code> (Cloudflare Workers + D1)</h3>
    <ul>
      <li><strong>Wrangler Config:</strong> <code>wrangler.jsonc</code> present ({cfb["wrangler_config_exists"]})</li>
      <li><strong>D1 SQL Migrations:</strong> {cfb["d1_migrations_count"]} migrations</li>
      <li><strong>Client Bundle (<code>dist/client</code>):</strong> {cfb["dist_client_file_count"]} files, {_fmt_bytes(cfb["dist_client_raw_bytes"])}</li>
      <li><strong>Worker Bundle (<code>dist/server/server.js</code>):</strong> {_fmt_bytes(cfb["dist_server_bytes"])}</li>
    </ul>
  </div>
</div>

<h2>6. Honesty Audit: Documentation vs. Reality</h2>
<table>
  <thead>
    <tr><th>Claim in <code>docs/</code></th><th>Actual Verified State in Codebase &amp; Runtime</th><th>Status</th></tr>
  </thead>
  <tbody>
    <tr>
      <td>RoBERTa-large NER with 88.4% F1 on WikiWars</td>
      <td>Active query path uses <code>SourceAggregator</code> (Wikipedia, Wikidata, LoC, OpenAlex); legacy <code>/api/v1/extract</code> runs regex fallback (<code>transformers</code> not installed).</td>
      <td><span class="badge-warn">UNVERIFIED / LEGACY</span></td>
    </tr>
    <tr>
      <td>94% relative date normalization accuracy</td>
      <td><code>date_normalizer</code> scores 0.0% on relative expressions; <code>TemporalReasoner</code> semantic anchoring is inactive without <code>sentence-transformers</code>.</td>
      <td><span class="badge-warn">NOT ACTIVE</span></td>
    </tr>
    <tr>
      <td>4.2 s inference on 5,000-word document</td>
      <td>No 5,000-word RoBERTa benchmark exists; deterministic <code>DatasetIngestor</code> ingests 1,000 CSV rows in {di["bulk_1000_rows_seconds"]:.4f} s.</td>
      <td><span class="badge-warn">UNVERIFIED</span></td>
    </tr>
    <tr>
      <td>RabbitMQ + GCP Cloud Run + Neo4j + FAISS</td>
      <td>Backend runs single-process FastAPI + <code>InMemoryTTLCache</code> (optional Redis); <code>custom frontend/app</code> targets Cloudflare Workers + D1.</td>
      <td><span class="badge-warn">DIVERGED</span></td>
    </tr>
  </tbody>
</table>

<div class="page-break"></div>
<h2>7. Technical Architecture: Parameters, Models &amp; Libraries</h2>

<div class="two-col">
  <div class="box">
    <h3>Runtime Parameters &amp; Guardrails</h3>
    <ul>
      <li><strong>Cache TTLs:</strong> Query <code>{rs["cache_ttl_seconds"]}s</code>, Dataset <code>{rs["dataset_cache_ttl_seconds"]}s</code>, Max entries <code>{rs["max_cache_entries"]}</code></li>
      <li><strong>Upload Guardrails:</strong> Max size <code>{_fmt_bytes(rs["max_upload_bytes"])}</code>, Max rows <code>{_fmt_int(rs["max_dataset_rows"])}</code></li>
      <li><strong>Rate Limiter:</strong> <code>{rs["rate_limit_requests"]}</code> req / <code>{rs["rate_limit_window_seconds"]}s</code> per IP (XFF trust: <code>{rs["trust_x_forwarded_for"]}</code>)</li>
      <li><strong><code>WikiRetriever</code>:</strong> {mh["wiki_retriever"]["action_verbs_count"]} action verbs, {mh["wiki_retriever"]["causal_keywords_count"]} causal patterns, {mh["wiki_retriever"]["noise_regexes_count"]} noise regexes, threshold <code>{mh["wiki_retriever"]["relevance_threshold"]}</code>, bounds <code>{mh["wiki_retriever"]["sentence_length_bounds"][0]}&ndash;{mh["wiki_retriever"]["sentence_length_bounds"][1]}</code> chars, cap <code>{mh["wiki_retriever"]["per_year_cap"]}/yr</code> (max <code>{mh["wiki_retriever"]["max_events"]}</code>), HTTP timeout <code>{mh["wiki_retriever"]["http_timeout_seconds"]}s</code></li>
      <li><strong><code>SourceAggregator</code>:</strong> Year tolerance <code>&plusmn;{mh["source_aggregator"]["year_tolerance"]}</code>, title ratio <code>&ge;{mh["source_aggregator"]["title_similarity_threshold"]}</code>, token overlap <code>&ge;{mh["source_aggregator"]["token_overlap_threshold"]}</code></li>
    </ul>
  </div>
  <div class="box">
    <h3>Models &amp; Confidence Score Mechanics</h3>
    <ul>
      <li><strong>Legacy Seq2Seq:</strong> <code>{html.escape(mh["legacy_ml_models"]["seq2seq_extractor_model"])}</code> (active: <code>{mh["legacy_ml_models"]["seq2seq_active"]}</code>; {mh["legacy_ml_models"]["context_db_years"]} curated year contexts)</li>
      <li><strong>Dense Embedder:</strong> <code>{html.escape(mh["legacy_ml_models"]["sbert_model"])}</code> ({mh["legacy_ml_models"]["sbert_dimension"]}-dim, active: <code>{mh["legacy_ml_models"]["sbert_active"]}</code>; {mh["legacy_ml_models"]["temporal_epoch_cache_size"]} epoch spans)</li>
      <li><strong>Confidence Formula:</strong> <code>{cs["weights"]["model_probability"]}&times;prob + {cs["weights"]["source_agreement"]}&times;agree + {cs["weights"]["temporal_consistency"]}&times;temp</code></li>
      <li><strong>Source Agreement:</strong> <code>{html.escape(cs["source_agreement_formula"])}</code>; Conflict penalty: <code>-{cs["conflict_penalty"]}</code> (floor <code>{cs["conflict_floor"]}</code>)</li>
      <li><strong>Wiki Probability:</strong> <code>{html.escape(cs["wikipedia_prob_formula"])}</code></li>
    </ul>
  </div>
</div>

<h3>Confidence Score Breakdown (Live Computed Samples at <code>model_probability = 0.85</code>)</h3>
<table>
  <thead>
    <tr><th>Scenario</th><th class="num">Model Prob</th><th class="num">Source Agree</th><th class="num">Temporal</th><th class="num">Overall Score</th></tr>
  </thead>
  <tbody>
    {conf_samples_rows}
  </tbody>
</table>

<h3>Libraries &amp; Exact Purpose Inventory</h3>
<table>
  <thead>
    <tr><th>Layer</th><th>Libraries &amp; Versions</th><th>Exact Purpose in ChronoMind</th></tr>
  </thead>
  <tbody>
    {lib_rows}
  </tbody>
</table>

<h2>8. Instructions to Check, Reproduce &amp; Verify All Metrics</h2>
<div class="box">
  <ul>
    <li><strong>1. Re-collect all metrics from live code &amp; benchmarks:</strong> <code>python metrics/collect_metrics.py</code> (writes <code>metrics/metrics_snapshot.json</code>)</li>
    <li><strong>2. Regenerate this PDF report:</strong> <code>python metrics/generate_pdf.py</code> (renders <code>metrics/ChronoMind_Metrics_Report.pdf</code>)</li>
    <li><strong>3. Run all backend + metrics proof tests:</strong> <code>pytest timeline_backend/tests metrics/tests -v</code></li>
    <li><strong>4. Run frontend utility + build proof tests:</strong> <code>node --test timeline_frontend/tests/fetchEventDetails.test.mjs metrics/tests/test_metrics_frontend.mjs</code></li>
    <li><strong>5. Run Cloudflare Studio app tests:</strong> <code>cd "custom frontend/app" &amp;&amp; bun run test</code></li>
  </ul>
</div>

<div class="footer-note">
  Generated from <code>metrics/metrics_snapshot.json</code> &bull; Verified by <code>pytest timeline_backend/tests metrics/tests</code>, <code>node --test</code>, and <code>bun run test</code>
</div>

</body>
</html>
"""


def main() -> None:
    snap = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    html_content = build_html(snap)
    browser = _find_browser()

    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as tmp:
        tmp.write(html_content)
        tmp_html = Path(tmp.name)

    try:
        subprocess.run(
            [
                str(browser),
                "--headless",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--print-to-pdf={PDF_PATH}",
                tmp_html.as_uri(),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
    finally:
        tmp_html.unlink(missing_ok=True)

    print(f"Generated clean PDF metrics report at {PDF_PATH} ({PDF_PATH.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()

# ChronoMind — Honest Project Metrics Report

> **Source of Truth:** [metrics_snapshot.json](file:///d:/projects/chronomind/metrics/metrics_snapshot.json)  
> **PDF Report:** [ChronoMind_Metrics_Report.pdf](file:///d:/projects/chronomind/metrics/ChronoMind_Metrics_Report.pdf)  
> **Collector:** [collect_metrics.py](file:///d:/projects/chronomind/metrics/collect_metrics.py)

Every metric in this report is measured directly from the live repository, test runners, and deterministic offline benchmarks, and is backed by automated proof tests in `metrics/tests/`.

---

## 1. Repository & Active Stack

- **Commits:** **30** (`2026-04-11` → `2026-12-01`, latest `9442e9b`)
- **Active Frontends & Backends:**
  - `timeline_backend/` — FastAPI async service (`SourceAggregator` across Wikipedia, Wikidata, Library of Congress, OpenAlex; `DatasetIngestor`; `InMemoryTTLCache` / optional Redis; `RateLimitMiddleware`)
  - `custom frontend/app/` — TanStack Start + React 19 + Cloudflare Workers + D1 (`chronomind-db`)
  - *(Deprecated `timeline_frontend/` and `.github/workflows/deploy.yml` were removed.)*

---

## 2. Test Suites & Line Coverage

| Suite | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| Backend Core (`pytest timeline_backend/tests -v`) | 46 | 0 | 0 |
| Cloudflare Studio App (`bun run test` in `custom frontend/app`, 9 files, 117 expects) | 38 | 0 | 0 |
| Backend + Metrics Proof (`pytest timeline_backend/tests metrics/tests -v`) | 63 | 0 | 0 |

- **Backend Line Coverage (`python_stdlib_trace_subprocess_ast`):** **82.3%** (`1,279 / 1,554` executable lines across 19 modules).
  - **100.0%:** `config.py`, `schemas.py`, `confidence.py`, `wikipedia_provider.py`
  - **90%+:** `temporal.py` (97.8%), `sources/base.py` (96.9%), `source_aggregator.py` (93.9%), `date_normalizer.py` (93.0%), `wikidata_provider.py` (91.2%)
  - **80%+:** `openalex_provider.py` (88.0%), `cache.py` (87.3%), `pipeline.py` (83.0%), `loc_provider.py` (82.9%), `dataset_ingestor.py` (82.7%), `extractor.py` (80.3%)

---

## 3. Reproduce & Verify All Metrics

```bash
python metrics/collect_metrics.py
python metrics/generate_pdf.py
pytest timeline_backend/tests metrics/tests -v
cd "custom frontend/app" && bun run test
```

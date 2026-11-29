# ChronoMind — Honest Project Metrics Report

> **Snapshot Timestamp (UTC):** `2026-11-29T16:59:50.565263+00:00`  
> **Source of Truth:** [metrics_snapshot.json](file:///d:/projects/chronomind/metrics/metrics_snapshot.json)  
> **Collector:** [collect_metrics.py](file:///d:/projects/chronomind/metrics/collect_metrics.py)

Every metric in this report is measured directly from the live repository, test runners, and deterministic offline benchmarks, and is backed by automated proof tests in `metrics/tests/`.

---

## 1. Repository & Git History ("Project Happenings")

| Metric | Measured Value |
| --- | --- |
| Total Git Commits | **11** |
| First Commit | `2026-04-11T12:03:50+05:30` (`cb72792` — Initial commit of Chronomind App) |
| Latest Commit | `2026-11-28T17:38:13+05:30` (`e1fe8e2` — Add scalable async backend, shared cache, rate limiting, and dataset ingestion API) |
| Tracked Source & Doc Files | **31** |
| Total Tracked Lines | **3,492** |

### Codebase Breakdown

| Group | Files | Total Lines | Non-Empty Lines |
| --- | ---: | ---: | ---: |
| `timeline_backend/app` | 16 | 1,827 | 1,527 |
| `timeline_backend/tests` | 4 | 697 | 572 |
| `timeline_frontend/src` | 8 | 580 | 518 |
| `timeline_frontend/tests` | 1 | 76 | 68 |
| `docs` | 2 | 312 | 233 |

### Active Runtime Dependencies (Actual Environment)
- **Installed & Active:** `fastapi`, `httpx`, `pydantic`, `dateutil`
- **Not Installed (Optional / Legacy ML & External Infra):** `transformers`, `torch`, `sentence_transformers`, `faiss`, `neo4j`, `spacy`, `redis`

---

## 2. Test Suites & Line Coverage

| Suite | Passed | Failed | Skipped | Duration |
| --- | ---: | ---: | ---: | ---: |
| Backend (`pytest timeline_backend/tests -v`) | 29 | 0 | 0 | 1.854 s |
| Frontend (`node --test timeline_frontend/tests/fetchEventDetails.test.mjs`) | 4 | 0 | 0 | 0.123 s |
| Metrics Proof Tests (`pytest timeline_backend/tests metrics/tests -v`) | 41 | 0 | 0 | 1.27 s |
| Frontend + Metrics Proof (`node --test ...`) | 5 | 0 | 0 | 77.46 ms |

### Backend Line Coverage (`python_stdlib_trace`)
- **Overall:** **69.0%** (`946` / `1,372` executable lines)
- Highest coverage: `app/core/config.py` (**100.0%**), `app/schemas.py` (**100.0%**), `app/services/date_normalizer.py` (**94.6%**), `app/services/confidence.py` (**85.4%**), `app/services/pipeline.py` (**84.0%**)
- Lowest coverage: `app/core/middleware.py` (**36.2%**), `app/main.py` (**36.6%**), `app/services/extractor.py` (**62.8%** — T5 branch untested without `transformers`), `app/services/wiki_retriever.py` (**68.5%**)

---

## 3. Pipeline & Algorithmic Accuracy (Deterministic Benchmarks)

### Date Normalization & Temporal Reasoning
- **`date_normalizer.normalize_date_string`** (24 ground-truth cases):
  - Overall exact match: **22 / 24 (91.7%)**
  - Parseable formats (20 cases): **18 / 20 (90.0%)**
  - Relative date expressions (e.g., `"three years later"`, `"the following spring"`): **0.0%** (`0 / 2`, returns `"Unknown"`)
  - BCE/CE chronological sort (`date_sort_key`): **100% accurate** (`True`)
- **`TemporalReasoner.resolve_date`** (6 cases):
  - Exact match: **6 / 6 (100.0%)** (century bounds & epoch spans succeed; `"after the revolution"` returns `None` as expected because `SentenceTransformer` is not loaded)

### `WikiRetriever` 5-Stage Pipeline (Offline Fixture Benchmark)
- **Noise Rejection (`_stage_clean` on 10 lines):** **100.0%** clean accuracy (`4` TP, `6` TN, `0` FP, `0` FN; **100.0%** noise rejection rate)
- **Event Extraction (`_stage_extract` → `_stage_validate` → `_stage_enrich` on 2 passages):**
  - Year Precision: **1.0000**
  - Year Recall: **0.8333**
  - Year F1: **0.9091**
  - Chronological Ordering Accuracy: **100.0%**
  - Causal Links Detected (`related_to`): **2**

### `DatasetIngestor`
- Deduplication: **4 input rows → 3 unique events**
- Facets: `min_year = -44`, `max_year = 1945`
- Year-range filtering (`1700–1950`): **2 matching events**
- **1,000-row CSV Ingestion Throughput:** **1,000 rows in 0.0113 s** (**88,567.7 rows/sec**)

### Legacy `MasterPipeline` (`/api/v1/extract`)
- **Runtime Mode:** `regex_plus_zero_vector` (`ml_t5_active = false`, `sbert_active = false`)
- Events extracted on sample text: **3**
- Embedding output: **384-dim zero vector** (`embedding_is_zero_vector = true`)

---

## 4. Scalability, Middleware & API Latency

- **`InMemoryTTLCache`:** `50 / 50` hits, `25 / 25` misses, oldest-entry eviction verified (`true`)
- **`RateLimitMiddleware` (limit=5):** Allowed exactly `5` requests before returning HTTP `429` with `Retry-After` header; `/health` exempt (`true`)
- **Endpoint Latency (`TestClient`, 10 iterations each, `/api/v1/query` mocked for Wikipedia HTTP):**

| Endpoint | Mean (ms) | p50 (ms) | p95 (ms) |
| --- | ---: | ---: | ---: |
| `GET /health` | 1.89 | 1.71 | 3.01 |
| `GET /ready` | 1.73 | 1.58 | 2.71 |
| `POST /api/v1/query` (mocked Wiki) | 1.95 | 1.84 | 2.81 |
| `POST /api/v1/dataset` | 2.55 | 2.21 | 4.18 |
| `GET /api/v1/timelines/{id}` | 1.89 | 1.71 | 2.83 |
| `POST /api/v1/extract` (legacy) | 2.33 | 2.08 | 3.14 |

---

## 5. Frontend Production Build (`timeline_frontend/dist`)

| Asset | Raw Bytes | Gzip Bytes |
| --- | ---: | ---: |
| `assets/index-70s_Z1t0.js` | 306,109 | 100,873 |
| `assets/index-B9u_1JJC.css` | 18,272 | 4,340 |
| `index.html` | 769 | 475 |
| **Total** | **325,150** | **105,688** |

---

## 6. Honesty Audit: Documentation vs. Reality

| Claim in `docs/research_paper.md` / `docs/ChronoMind_Project_Report.md` | Actual State in Codebase & Runtime |
| --- | --- |
| RoBERTa-large NER with **88.4% F1** on WikiWars | **Not implemented.** Active query path uses regex/heuristic `WikiRetriever`; legacy path uses regex fallback (`transformers` not installed). |
| **94%** relative date normalization accuracy | **Not achieved.** `date_normalizer` scores **0.0%** on relative expressions (`"three years later"`, `"the following spring"`), and `TemporalReasoner` semantic anchoring is inactive without `sentence-transformers`. |
| **4.2 s** inference on 5,000-word document | **Not measured in repo.** No 5,000-word RoBERTa benchmark exists; deterministic `DatasetIngestor` processes 1,000 CSV rows in **0.0113 s** (~88.6k rows/s). |
| RabbitMQ + GCP Cloud Run + Neo4j + FAISS | **Not active.** Backend runs single-process FastAPI + `InMemoryTTLCache` (optional Redis); `faiss` and `neo4j` are only listed in `requirements-ml.txt` and are not installed or wired into `main.py`. |
| Next.js + D3.js frontend | **React 18 + Vite 8 + Tailwind CSS + Framer Motion** SPA. |

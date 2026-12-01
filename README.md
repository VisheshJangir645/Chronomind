# ⏳ ChronoMind

> **Multi-source historical corroboration & schema-agnostic dataset timeline engine — built with FastAPI, TanStack Start, and Cloudflare Workers + D1.**

![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![Python](https://img.shields.io/badge/Python-14354C?style=for-the-badge&logo=python&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)
![Cloudflare Workers](https://img.shields.io/badge/Cloudflare_Workers-F38020?style=for-the-badge&logo=cloudflare&logoColor=white)

ChronoMind turns historical queries, unstructured narratives, and arbitrary tabular/JSON datasets into interactive, confidence-scored chronologies with relationship mapping.

---

## Key Capabilities

- **Multi-Source Historical Corroboration (`POST /api/v1/query`):** Queries **Wikipedia**, **Wikidata (SPARQL)**, **Library of Congress**, and **OpenAlex** concurrently, merges overlapping events, flags date conflicts across sources, and computes transparent confidence scores.
- **Schema-Agnostic Dataset Ingestion (`POST /api/v1/dataset`):** Upload `CSV`, `TSV`, `JSON`, or `JSONL` exports (including nested DB/API JSON). Automatically flattens records, infers columns via header aliases and content heuristics (or accepts explicit `ColumnMapping`), preserves unmapped fields as `key_facts`, and caches paginated facets.
- **Faceted Timeline Exploration (`GET /api/v1/timelines/{dataset_id}`):** Filter cached dataset timelines by keyword (`q`), year range (`start_year`, `end_year`), `actor`, and `location` with pagination.
- **Studio Workspace (`custom frontend/app/`):** TanStack Start + React 19 UI on Cloudflare Workers + D1 with Archive/Dataset composer modes, interactive timeline & SVG relationship map, entity index, and saved project timelines.

---

## Project Structure

```text
chronomind/
├── .github/workflows/       # CI (backend + Studio frontend) & GitHub Pages deployment
├── custom frontend/app/     # Primary Studio UI (TanStack Start + Cloudflare Workers + D1)
├── docs/                    # Academic project report & research proposal
├── metrics/                 # Deterministic benchmarks, snapshot, and audit report
├── timeline_backend/        # FastAPI service (Docker / Render)
│   ├── app/
│   │   ├── core/            # Env config, proxy-aware rate limiting, request ID middleware
│   │   ├── main.py          # API routes (/api/v1/query, /dataset, /timelines/{id}, /extract, /health, /ready)
│   │   ├── schemas.py       # Pydantic v2 request/response models
│   │   └── services/        # source_aggregator, sources/*, wiki_retriever, dataset_ingestor, date_normalizer, cache
│   ├── tests/               # Pytest unit & API test suite
│   ├── Dockerfile
│   ├── requirements.txt     # Lightweight runtime dependencies
│   └── requirements-ml.txt  # Optional ML dependencies for legacy /api/v1/extract
└── timeline_frontend/       # Lightweight React 18 + Vite static UI (GitHub Pages / Nginx)
```

---

## Environment Variables (Backend)

- `ALLOWED_ORIGINS` — Comma-separated CORS origins (default: `*`)
- `REDIS_URL` — Optional Redis URL for shared multi-replica caching & rate limiting (defaults to in-memory TTL cache)
- `CACHE_TTL_SECONDS` / `DATASET_CACHE_TTL_SECONDS` — Cache TTLs (defaults: `1800` / `7200`)
- `MAX_UPLOAD_BYTES` / `MAX_DATASET_ROWS` — Dataset upload guardrails (defaults: `10485760` bytes / `5000` rows)
- `RATE_LIMIT_REQUESTS` / `RATE_LIMIT_WINDOW_SECONDS` — Per-IP sliding-window rate limits (defaults: `120` requests / `60`s)
- `TRUST_X_FORWARDED_FOR` / `TRUSTED_PROXIES` — Opt-in proxy header trust for rate limiting behind reverse proxies (defaults: `false` / empty)

---

## Quick Start

### 1. Backend (`timeline_backend`)
```bash
cd timeline_backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Run backend & metrics tests:
```bash
pytest timeline_backend/tests metrics/tests -v
```

### 2. Primary Studio Frontend (`custom frontend/app`)
```bash
cd "custom frontend/app"
bun install
bun run dev
```

Run Studio checks, tests, lint, typecheck & build:
```bash
cd "custom frontend/app"
bun run check:adapted
bun run test
bun run lint
bun run typecheck
bun run build
```

### 3. Lightweight Static Frontend (`timeline_frontend`)
```bash
cd timeline_frontend
cp .env.example .env.local
npm install
npm run dev
```

Run static frontend tests & build:
```bash
node --test timeline_frontend/tests/fetchEventDetails.test.mjs
cd timeline_frontend && npm run build
```

---

## Benchmarks & Honesty Audit

Deterministic benchmarks, line coverage, and an audit of implemented vs. aspirational features are tracked in [metrics/REPORT.md](metrics/REPORT.md).

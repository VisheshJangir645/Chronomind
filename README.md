# ⏳ ChronoMind

> **A full-stack application for visualizing historical events, uncovering hidden connections, and generating interactive timelines.**

![React](https://img.shields.io/badge/React-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)
![Vite](https://img.shields.io/badge/Vite-B73BFE?style=for-the-badge&logo=vite&logoColor=FFD62E)
![Python](https://img.shields.io/badge/Python-14354C?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)

---

## Project Structure

```text
chronomind/
├── .github/workflows/       # GitHub Pages CI/CD for timeline_frontend
├── docs/                    # Project report and research paper
├── timeline_backend/        # FastAPI service (Render / Docker)
│   ├── app/
│   │   ├── core/            # Environment config, rate limiting, and request ID middleware
│   │   ├── main.py          # API routes (/api/v1/query, /api/v1/dataset, /api/v1/timelines/{id}, /api/v1/extract, /health, /ready)
│   │   ├── schemas.py       # Pydantic request/response models
│   │   └── services/        # wiki_retriever, dataset_ingestor, date_normalizer, cache, pipeline, extractor, temporal, confidence, embeddings
│   ├── tests/               # Pytest unit & API tests
│   ├── Dockerfile
│   ├── requirements.txt     # Lightweight runtime dependencies
│   └── requirements-ml.txt  # Optional ML dependencies for /api/v1/extract
└── timeline_frontend/       # React + Vite + Tailwind CSS UI (GitHub Pages / Nginx)
    ├── src/
    │   ├── App.jsx
    │   ├── components/      # EventCard, TimelineView, ThemeToggle
    │   ├── context/         # ThemeContext (dark/light mode)
    │   └── utils/           # Client-side Wikipedia enrichment
    ├── tests/               # Node test suite for frontend utilities
    ├── .env.example
    └── Dockerfile
```

## API Endpoints

- `POST /api/v1/query` — Generate a chronological timeline from a historical topic/person/event query.
- `POST /api/v1/dataset` — Upload a `CSV`, `TSV`, `JSON`, or `JSONL` historical dataset (with optional `mapping` JSON and `source_name`) to normalize, deduplicate, link, and cache as an interactive timeline.
- `GET /api/v1/timelines/{dataset_id}` — Query, filter (`q`, `start_year`, `end_year`, `actor`, `location`), and paginate (`page`, `page_size`) a cached dataset timeline.
- `POST /api/v1/extract` — Legacy unstructured text extraction endpoint.
- `GET /health` & `GET /ready` — Liveness and cache-readiness probes.

## Environment Variables (Backend)

- `ALLOWED_ORIGINS` — Comma-separated CORS origins (default: `*`)
- `REDIS_URL` — Optional Redis URL for shared multi-replica caching (requires `redis` package; defaults to in-memory TTL cache)
- `CACHE_TTL_SECONDS` / `DATASET_CACHE_TTL_SECONDS` — Cache TTLs (defaults: `1800` / `7200`)
- `MAX_UPLOAD_BYTES` / `MAX_DATASET_ROWS` — Dataset upload guardrails (defaults: `10485760` bytes / `5000` rows)
- `RATE_LIMIT_REQUESTS` / `RATE_LIMIT_WINDOW_SECONDS` — Per-IP sliding-window rate limits (defaults: `120` requests / `60`s)

## Quick Start

### Backend
```bash
cd timeline_backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Run backend tests:
```bash
pytest timeline_backend/tests -v
```

### Frontend
```bash
cd timeline_frontend
cp .env.example .env.local
npm install
npm run dev
```

Run frontend tests & build:
```bash
node --test timeline_frontend/tests/fetchEventDetails.test.mjs
npm run build
```

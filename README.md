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
│   │   ├── main.py          # API routes (/api/v1/query, /api/v1/extract, /health)
│   │   ├── schemas.py       # Pydantic request/response models
│   │   └── services/        # wiki_retriever, pipeline, extractor, temporal, confidence, embeddings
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

import json
import logging
import uuid
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.middleware import RateLimitMiddleware, RequestIDMiddleware
from app.schemas import ChronoEvent, ColumnMapping, DatasetFacets, QueryRequest, TextRequest, TimelineResponse
from app.services.cache import create_cache_backend
from app.services.dataset_ingestor import dataset_ingestor
from app.services.wiki_retriever import wiki_retriever

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

shared_cache = create_cache_backend(
    redis_url=settings.redis_url,
    default_ttl=settings.cache_ttl_seconds,
    max_entries=settings.max_cache_entries,
)
wiki_retriever.cache = shared_cache


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Starting ChronoMind API (v3.1.0)...")
    yield
    await wiki_retriever.close()
    await shared_cache.close()
    logger.info("Shutting down ChronoMind API...")


app = FastAPI(
    title="ChronoMind API",
    description="Query-driven and dataset-driven historical timeline generation.",
    version="3.1.0",
    lifespan=lifespan,
)

app.add_middleware(RequestIDMiddleware)
app.add_middleware(
    RateLimitMiddleware,
    max_requests=settings.rate_limit_requests,
    window_seconds=settings.rate_limit_window_seconds,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.post("/api/v1/query", response_model=TimelineResponse, summary="Generate timeline from query")
async def query_timeline(request: QueryRequest):
    """
    Accepts a topic/person/event query. Fetches Wikipedia data asynchronously,
    extracts events, and returns a structured chronological timeline.
    """
    try:
        data = await wiki_retriever.fetch_historical_data(request.query)

        events = [
            ChronoEvent(
                id=str(uuid.uuid4()),
                title=raw.get("title", "Historical Event"),
                description=raw.get("description", ""),
                date_normalized=raw.get("date", "Unknown"),
                raw_date_string=raw.get("date", ""),
                people=raw.get("people", []),
                locations=[raw.get("location")] if raw.get("location") else [],
                relevance_score=raw.get("relevance_score"),
                related_to=raw.get("related_to"),
                sources=["Wikipedia"],
            )
            for raw in data.get("events", [])
        ]

        return TimelineResponse(
            events=events,
            topic=data.get("topic"),
            summary=data.get("summary"),
            thumbnail=data.get("thumbnail"),
            images=data.get("images", []),
            total_count=len(events),
        )
    except Exception as e:
        logger.error(f"Query pipeline failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/v1/dataset", response_model=TimelineResponse, summary="Reorganize a historical dataset into a timeline")
async def ingest_dataset(
    file: UploadFile = File(...),
    mapping: Optional[str] = Form(None),
    source_name: Optional[str] = Form(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    """
    Accepts a CSV, TSV, JSON, or JSONL historical dataset, normalizes dates and entities,
    caches the timeline under a dataset_id for paginated filtering, and returns the first page.
    """
    try:
        parsed_mapping = ColumnMapping(**json.loads(mapping)) if mapping else None
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid column mapping JSON: {e}")

    try:
        content = await file.read()
        events_data, facets = dataset_ingestor.ingest(
            content=content,
            filename=file.filename or "dataset.csv",
            mapping=parsed_mapping,
            source_name=source_name,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Dataset ingestion failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

    dataset_id = str(uuid.uuid4())
    await shared_cache.set(
        f"dataset:{dataset_id}",
        {"events": events_data, "facets": facets.model_dump(), "topic": source_name or file.filename},
        ttl_seconds=settings.dataset_cache_ttl_seconds,
    )

    page_items, total = dataset_ingestor.filter_and_paginate(
        events_data, page=page, page_size=page_size
    )

    return TimelineResponse(
        events=page_items,
        topic=source_name or file.filename or "Uploaded Dataset",
        dataset_id=dataset_id,
        total_count=total,
        page=page,
        page_size=page_size,
        facets=facets,
    )


@app.get("/api/v1/timelines/{dataset_id}", response_model=TimelineResponse, summary="Query and paginate a cached dataset timeline")
async def get_dataset_timeline(
    dataset_id: str,
    q: Optional[str] = Query(None, description="Keyword search across title and description"),
    start_year: Optional[int] = Query(None),
    end_year: Optional[int] = Query(None),
    actor: Optional[str] = Query(None),
    location: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    cached = await shared_cache.get(f"dataset:{dataset_id}")
    if cached is None:
        raise HTTPException(status_code=404, detail="Dataset timeline not found or expired.")

    page_items, total = dataset_ingestor.filter_and_paginate(
        cached["events"],
        q=q,
        start_year=start_year,
        end_year=end_year,
        actor=actor,
        location=location,
        page=page,
        page_size=page_size,
    )

    return TimelineResponse(
        events=page_items,
        topic=cached.get("topic"),
        dataset_id=dataset_id,
        total_count=total,
        page=page,
        page_size=page_size,
        facets=DatasetFacets(**cached["facets"]),
    )


@app.post("/api/v1/extract", response_model=TimelineResponse, summary="Extract from text (legacy)")
async def extract_timeline(request: TextRequest):
    """Backward-compatible text extraction endpoint."""
    try:
        from app.services.pipeline import MasterPipeline
        pipeline = MasterPipeline()
        events = pipeline.process_document(request.text)
        return TimelineResponse(events=events, total_count=len(events))
    except Exception as e:
        logger.error(f"Extraction failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/health", status_code=200)
async def health_check():
    return {"status": "ok", "version": "3.1.0", "mode": "query-and-dataset"}


@app.get("/ready", status_code=200)
async def readiness_check():
    cache_ok = await shared_cache.ping()
    if not cache_ok:
        raise HTTPException(status_code=503, detail="Cache backend unavailable")
    return {"status": "ready", "cache": "ok"}

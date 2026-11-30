import logging
from typing import List

import httpx

from app.services.sources.base import SourceProvider, SourceResult

logger = logging.getLogger(__name__)

OPENALEX_WORKS_URL = "https://api.openalex.org/works"


class OpenAlexProvider(SourceProvider):
    """Fetches scholarly historical literature citations from OpenAlex."""

    name = "openalex"

    async def fetch(self, query: str, client: httpx.AsyncClient) -> SourceResult:
        try:
            resp = await client.get(
                OPENALEX_WORKS_URL,
                params={"search": query, "per-page": 4, "sort": "relevance_score:desc"},
                timeout=6.0,
            )
            resp.raise_for_status()
            works = resp.json().get("results", [])
        except Exception as e:
            logger.warning(f"OpenAlexProvider failed for '{query}': {e}")
            return SourceResult(source_name="OpenAlex")

        notes: List[str] = []
        for work in works:
            if not isinstance(work, dict):
                continue
            title = str(work.get("title") or "").strip()
            year = work.get("publication_year")
            citations = work.get("cited_by_count", 0)
            if title and year:
                notes.append(f"{title} ({year}, {citations} citations)")

        return SourceResult(source_name="OpenAlex", scholarly_notes=notes)

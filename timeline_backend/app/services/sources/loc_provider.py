import logging
from typing import List

import httpx

from app.services.date_normalizer import normalize_date_string
from app.services.sources.base import SourceEvent, SourceProvider, SourceResult

logger = logging.getLogger(__name__)

LOC_SEARCH_URL = "https://www.loc.gov/search/"


class LocProvider(SourceProvider):
    """Fetches primary archival records (newspapers, photos, manuscripts) from Library of Congress."""

    name = "loc"

    async def fetch(self, query: str, client: httpx.AsyncClient) -> SourceResult:
        try:
            resp = await client.get(
                LOC_SEARCH_URL,
                params={"q": query, "fo": "json", "c": 10},
                timeout=8.0,
            )
            resp.raise_for_status()
            results = resp.json().get("results", [])
        except Exception as e:
            logger.warning(f"LocProvider failed for '{query}': {e}")
            return SourceResult(source_name="Library of Congress")

        events: List[SourceEvent] = []
        for item in results:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            if not title:
                continue

            raw_date = ""
            dates = item.get("dates") or []
            if isinstance(dates, list) and dates:
                raw_date = str(dates[0]).strip()
            elif item.get("date"):
                raw_date = str(item.get("date")).strip()

            date_norm, year_int = normalize_date_string(raw_date)
            if year_int is None:
                continue

            desc_list = item.get("description") or []
            desc = (
                str(desc_list[0]).strip()
                if isinstance(desc_list, list) and desc_list
                else str(item.get("description") or title).strip()
            )

            locs = [str(l).strip() for l in (item.get("location") or []) if str(l).strip()][:3]
            images = item.get("image_url") or []
            image_url = str(images[0]).strip() if isinstance(images, list) and images else None
            record_url = str(item.get("id") or item.get("url") or "").strip()

            key_facts = [f"Archival record: {record_url}"] if record_url else []
            events.append(
                SourceEvent(
                    title=title[:90],
                    description=desc[:500],
                    date_normalized=date_norm,
                    raw_date_string=raw_date or date_norm,
                    source_name="Library of Congress",
                    locations=locs,
                    key_facts=key_facts,
                    image_url=image_url,
                    relevance_score=0.68,
                    model_probability=0.88,
                )
            )

        return SourceResult(source_name="Library of Congress", events=events[:6])

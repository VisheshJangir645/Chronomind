import logging
import re
from typing import List, Optional

import httpx

from app.services.date_normalizer import normalize_date_string
from app.services.sources.base import SourceEvent, SourceProvider, SourceResult

logger = logging.getLogger(__name__)

WIKIDATA_API = "https://www.wikidata.org/w/api.php"
WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"
WIKIDATA_DATE_RE = re.compile(r'^([+-]?\d{1,5})-(\d{2})-(\d{2})')


def parse_wikidata_timestamp(raw_time: str) -> str:
    """Convert Wikidata ISO-like timestamp (e.g. '-0044-03-15T00:00:00Z' or '+1789-07-14T00:00:00Z') to YYYY-MM-DD."""
    m = WIKIDATA_DATE_RE.match(raw_time.strip())
    if not m:
        normalized, _ = normalize_date_string(raw_time)
        return normalized
    year_num = int(m.group(1))
    month = m.group(2) if m.group(2) != "00" else "01"
    day = m.group(3) if m.group(3) != "00" else "01"
    prefix = f"-{abs(year_num):04d}" if year_num < 0 else f"{year_num:04d}"
    return f"{prefix}-{month}-{day}"


class WikidataProvider(SourceProvider):
    """Fetches structured historical events, dates, participants, and causal links from Wikidata."""

    name = "wikidata"

    async def _search_entity_id(self, query: str, client: httpx.AsyncClient) -> Optional[str]:
        resp = await client.get(
            WIKIDATA_API,
            params={
                "action": "wbsearchentities",
                "search": query,
                "language": "en",
                "limit": 1,
                "format": "json",
            },
            timeout=6.0,
        )
        resp.raise_for_status()
        results = resp.json().get("search", [])
        return results[0]["id"] if results else None

    async def fetch(self, query: str, client: httpx.AsyncClient) -> SourceResult:
        try:
            qid = await self._search_entity_id(query, client)
            if not qid:
                return SourceResult(source_name="Wikidata")

            sparql = f"""
            SELECT ?item ?itemLabel ?itemDescription ?date ?locationLabel ?causeLabel ?effectLabel ?image WHERE {{
              {{
                wd:{qid} wdt:P527|wdt:P793|wdt:P1542 ?item .
              }} UNION {{
                ?item wdt:P361|wdt:P1269 wd:{qid} .
              }} UNION {{
                BIND(wd:{qid} AS ?item)
              }}
              OPTIONAL {{ ?item wdt:P585 ?p585 . }}
              OPTIONAL {{ ?item wdt:P580 ?p580 . }}
              BIND(COALESCE(?p585, ?p580) AS ?date)
              FILTER(BOUND(?date))
              OPTIONAL {{ ?item wdt:P276 ?location . }}
              OPTIONAL {{ ?item wdt:P828 ?cause . }}
              OPTIONAL {{ ?item wdt:P1542 ?effect . }}
              OPTIONAL {{ ?item wdt:P18 ?image . }}
              SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
            }}
            LIMIT 15
            """

            resp = await client.get(
                WIKIDATA_SPARQL,
                params={"query": sparql, "format": "json"},
                headers={"Accept": "application/sparql-results+json"},
                timeout=8.0,
            )
            resp.raise_for_status()
            bindings = resp.json().get("results", {}).get("bindings", [])
        except Exception as e:
            logger.warning(f"WikidataProvider failed for '{query}': {e}")
            return SourceResult(source_name="Wikidata")

        seen_titles = set()
        events: List[SourceEvent] = []
        for row in bindings:
            title = row.get("itemLabel", {}).get("value", "").strip()
            raw_date = row.get("date", {}).get("value", "").strip()
            if not title or not raw_date or title.startswith("Q"):
                continue

            date_norm = parse_wikidata_timestamp(raw_date)
            dedup = (date_norm, title.lower())
            if dedup in seen_titles:
                continue
            seen_titles.add(dedup)

            desc = row.get("itemDescription", {}).get("value", "").strip() or title
            loc = row.get("locationLabel", {}).get("value", "").strip()
            cause = row.get("causeLabel", {}).get("value", "").strip()
            effect = row.get("effectLabel", {}).get("value", "").strip()
            image = row.get("image", {}).get("value", "").strip() or None

            events.append(
                SourceEvent(
                    title=title,
                    description=desc,
                    date_normalized=date_norm,
                    raw_date_string=raw_date.split("T")[0],
                    source_name="Wikidata",
                    locations=[loc] if loc and not loc.startswith("Q") else [],
                    causes=[cause] if cause and not cause.startswith("Q") else [],
                    leads_to=[effect] if effect and not effect.startswith("Q") else [],
                    image_url=image,
                    relevance_score=0.78,
                    model_probability=0.92,
                )
            )

        return SourceResult(source_name="Wikidata", events=events)

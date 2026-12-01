import asyncio
import logging
import re
import uuid
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Tuple

import httpx

from app.core.config import settings
from app.schemas import ChronoEvent, ConfidenceMetrics, DatasetFacets
from app.services.cache import CacheBackend, InMemoryTTLCache
from app.services.dataset_ingestor import dataset_ingestor
from app.services.date_normalizer import date_sort_key
from app.services.sources.base import SourceEvent, SourceProvider, SourceResult
from app.services.sources.loc_provider import LocProvider
from app.services.sources.openalex_provider import OpenAlexProvider
from app.services.sources.wikidata_provider import WikidataProvider
from app.services.sources.wikipedia_provider import WikipediaProvider
from app.services.wiki_retriever import CAUSAL_PATTERN

logger = logging.getLogger(__name__)

TOKEN_RE = re.compile(r'[a-z0-9]{3,}')
DEFAULT_PROVIDERS = ["wikipedia", "wikidata", "loc", "openalex"]


def _tokens(text: str) -> set[str]:
    return set(TOKEN_RE.findall(text.lower()))


def _events_match(a: SourceEvent, b_date: str, b_title: str, b_people: List[str]) -> bool:
    ya, _, _ = date_sort_key(a.date_normalized)
    yb, _, _ = date_sort_key(b_date)
    if ya == 999999 or yb == 999999 or abs(ya - yb) > 1:
        return False

    title_a = a.title.lower()
    title_b = b_title.lower()
    if SequenceMatcher(None, title_a, title_b).ratio() >= 0.65:
        return True

    tok_a = _tokens(title_a) | _tokens(" ".join(a.people))
    tok_b = _tokens(title_b) | _tokens(" ".join(b_people))
    if not tok_a or not tok_b:
        return False
    overlap = len(tok_a & tok_b) / min(len(tok_a), len(tok_b))
    return overlap >= 0.5


def _compute_confidence(
    model_probability: float,
    sources: List[str],
    date_normalized: str,
    conflict_flag: bool,
) -> ConfidenceMetrics:
    unique_sources = len(set(sources))
    source_agreement = 0.0 if unique_sources <= 1 else 1.0 - (1.0 / (unique_sources + 1))

    is_precise_date = bool(
        date_normalized != "Unknown" and not date_normalized.endswith("-01-01")
    )
    temporal_consistency = 1.0 if is_precise_date else 0.75
    if conflict_flag:
        temporal_consistency = max(0.1, temporal_consistency - 0.45)

    overall = (
        (model_probability * 0.4)
        + (source_agreement * 0.4)
        + (temporal_consistency * 0.2)
    )
    return ConfidenceMetrics(
        overall_score=round(min(max(overall, 0.0), 1.0), 3),
        model_probability=round(model_probability, 3),
        source_agreement=round(source_agreement, 3),
        temporal_consistency=round(temporal_consistency, 3),
    )


class SourceAggregator:
    """
    Fans out historical queries across Wikipedia, Wikidata, Library of Congress, and OpenAlex,
    corroborates overlapping events, detects date conflicts, and scores confidence.
    """

    USER_AGENT = "ChronoMind/3.1 (https://github.com/VisheshJangir645/Chronomind)"

    def __init__(self, cache: Optional[CacheBackend] = None):
        self.cache: CacheBackend = cache or InMemoryTTLCache(
            default_ttl=settings.cache_ttl_seconds,
            max_entries=settings.max_cache_entries,
        )
        self._client: Optional[httpx.AsyncClient] = None
        self.providers: Dict[str, SourceProvider] = {
            "wikipedia": WikipediaProvider(),
            "wikidata": WikidataProvider(),
            "loc": LocProvider(),
            "openalex": OpenAlexProvider(),
        }

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                headers={"User-Agent": self.USER_AGENT},
                timeout=httpx.Timeout(10.0),
                follow_redirects=True,
                limits=httpx.Limits(max_connections=50, max_keepalive_connections=20),
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    async def fetch_aggregated_timeline(
        self, query: str, sources: Optional[List[str]] = None
    ) -> Dict:
        requested = [
            s.strip().lower()
            for s in (sources or DEFAULT_PROVIDERS)
            if s.strip().lower() in self.providers
        ] or DEFAULT_PROVIDERS

        cache_key = f"agg:{query.strip().lower()}:{','.join(sorted(requested))}"
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        client = await self._get_client()
        raw_results = await asyncio.gather(
            *(self.providers[name].fetch(query, client) for name in requested),
            return_exceptions=True,
        )

        topic: Optional[str] = None
        summary: Optional[str] = None
        thumbnail: Optional[str] = None
        images: List[str] = []
        scholarly_notes: List[str] = []
        candidate_events: List[SourceEvent] = []

        for result in raw_results:
            if isinstance(result, Exception):
                logger.warning(f"Source provider raised error: {result}")
                continue
            if not isinstance(result, SourceResult):
                continue
            if result.topic and not topic:
                topic = result.topic
            if result.summary and not summary:
                summary = result.summary
            if result.thumbnail and not thumbnail:
                thumbnail = result.thumbnail
            images.extend(result.images)
            scholarly_notes.extend(result.scholarly_notes)
            candidate_events.extend(result.events)

        merged_events = self._corroborate_and_merge(candidate_events, scholarly_notes)
        facets = dataset_ingestor.compute_facets([ev.model_dump() for ev in merged_events])

        payload = {
            "topic": topic or query,
            "summary": summary,
            "thumbnail": thumbnail,
            "images": list(dict.fromkeys(images))[:6],
            "events": [ev.model_dump() for ev in merged_events],
            "facets": facets.model_dump(),
        }

        await self.cache.set(cache_key, payload, ttl_seconds=settings.cache_ttl_seconds)
        return payload

    def _corroborate_and_merge(
        self, candidates: List[SourceEvent], scholarly_notes: List[str]
    ) -> List[ChronoEvent]:
        clusters: List[Dict] = []

        for cand in candidates:
            matched_cluster: Optional[Dict] = None
            for cluster in clusters:
                if _events_match(cand, cluster["date_normalized"], cluster["title"], cluster["people"]):
                    matched_cluster = cluster
                    break

            if matched_cluster is None:
                clusters.append({
                    "title": cand.title,
                    "description": cand.description,
                    "date_normalized": cand.date_normalized,
                    "raw_date_string": cand.raw_date_string,
                    "people": list(cand.people),
                    "locations": list(cand.locations),
                    "causes": list(cand.causes),
                    "leads_to": list(cand.leads_to),
                    "key_facts": list(cand.key_facts),
                    "sources": [cand.source_name],
                    "date_sources": [(cand.source_name, cand.date_normalized)],
                    "conflict_flag": False,
                    "image_url": cand.image_url,
                    "relevance_score": cand.relevance_score,
                    "related_to": cand.related_to,
                    "model_probability": cand.model_probability,
                })
            else:
                if cand.source_name not in matched_cluster["sources"]:
                    matched_cluster["sources"].append(cand.source_name)
                if len(cand.description) > len(matched_cluster["description"]):
                    matched_cluster["description"] = cand.description

                matched_cluster["people"] = list(dict.fromkeys(matched_cluster["people"] + cand.people))
                matched_cluster["locations"] = list(dict.fromkeys(matched_cluster["locations"] + cand.locations))
                matched_cluster["causes"] = list(dict.fromkeys(matched_cluster["causes"] + cand.causes))
                matched_cluster["leads_to"] = list(dict.fromkeys(matched_cluster["leads_to"] + cand.leads_to))
                matched_cluster["key_facts"] = list(dict.fromkeys(matched_cluster["key_facts"] + cand.key_facts))
                if not matched_cluster["image_url"] and cand.image_url:
                    matched_cluster["image_url"] = cand.image_url
                matched_cluster["model_probability"] = max(
                    matched_cluster["model_probability"], cand.model_probability
                )

                # Detect date conflict across independent sources
                existing_dates = {d for _, d in matched_cluster["date_sources"] if d != "Unknown"}
                if cand.date_normalized != "Unknown" and existing_dates and cand.date_normalized not in existing_dates:
                    matched_cluster["conflict_flag"] = True
                    prev_src, prev_date = matched_cluster["date_sources"][0]
                    note = f"Date discrepancy: {prev_src} ({prev_date}) vs {cand.source_name} ({cand.date_normalized})"
                    if note not in matched_cluster["key_facts"]:
                        matched_cluster["key_facts"].append(note)
                matched_cluster["date_sources"].append((cand.source_name, cand.date_normalized))

        clusters.sort(key=lambda c: date_sort_key(c["date_normalized"]))

        # Unified post-merge causal/entity linking across all providers
        for i in range(1, len(clusters)):
            curr = clusters[i]
            if curr["related_to"]:
                continue
            prev = clusters[i - 1]
            has_causal = bool(CAUSAL_PATTERN.search(curr["description"]))
            shared_actor = bool(set(curr["people"]) & set(prev["people"]))
            shared_loc = bool(set(curr["locations"]) & set(prev["locations"]))
            explicit_cause = bool(
                any(prev["title"].lower() in c.lower() for c in curr["causes"])
                or any(curr["title"].lower() in e.lower() for e in prev["leads_to"])
            )
            if has_causal or shared_actor or shared_loc or explicit_cause:
                curr["related_to"] = prev["title"]

        chrono_events: List[ChronoEvent] = []
        for idx, c in enumerate(clusters[:18]):
            confidence = _compute_confidence(
                model_probability=c["model_probability"],
                sources=c["sources"],
                date_normalized=c["date_normalized"],
                conflict_flag=c["conflict_flag"],
            )
            key_facts = list(c["key_facts"])
            related_context = None
            if idx == 0 and scholarly_notes:
                related_context = f"Scholarly references: {'; '.join(scholarly_notes[:2])}"
                key_facts.extend([f"Scholarship: {n}" for n in scholarly_notes[:2]])

            chrono_events.append(
                ChronoEvent(
                    id=str(uuid.uuid4()),
                    title=c["title"],
                    description=c["description"],
                    date_normalized=c["date_normalized"],
                    raw_date_string=c["raw_date_string"],
                    people=c["people"],
                    locations=c["locations"],
                    causes=c["causes"],
                    leads_to=c["leads_to"],
                    key_facts=key_facts,
                    image_url=c["image_url"],
                    related_context=related_context,
                    confidence=confidence,
                    sources=c["sources"],
                    conflict_flag=c["conflict_flag"],
                    relevance_score=c["relevance_score"],
                    related_to=c["related_to"],
                )
            )

        return chrono_events


source_aggregator = SourceAggregator()

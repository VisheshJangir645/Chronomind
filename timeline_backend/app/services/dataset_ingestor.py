import csv
import io
import json
import uuid
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from app.core.config import settings
from app.schemas import ChronoEvent, ColumnMapping, DatasetFacets
from app.services.date_normalizer import date_sort_key, normalize_date_string
from app.services.wiki_retriever import CAUSAL_PATTERN, LOCATION_RE, PROPER_NOUN_RE, SKIP_PROPER_NOUNS


FIELD_ALIASES = {
    "date": ("date", "year", "timestamp", "when", "time", "date_normalized", "raw_date_string"),
    "title": ("title", "event", "headline", "name", "subject"),
    "description": ("description", "summary", "details", "narrative", "text", "body", "notes"),
    "people": ("people", "actors", "persons", "figures", "person", "actor"),
    "locations": ("locations", "location", "place", "region", "country", "city"),
    "source": ("source", "sources", "reference", "citation"),
}


def _split_list_field(val: Any) -> List[str]:
    if val is None:
        return []
    if isinstance(val, list):
        return [str(v).strip() for v in val if str(v).strip()]
    raw = str(val).strip()
    if not raw:
        return []
    sep = ";" if ";" in raw else ","
    return [part.strip() for part in raw.split(sep) if part.strip()]


class DatasetIngestor:
    """
    Parses, normalizes, deduplicates, and indexes historical datasets (CSV/TSV/JSON/JSONL)
    into ChronoEvent timelines with server-side filtering and facet extraction.
    """

    def parse_raw_bytes(self, content: bytes, filename: str) -> List[Dict[str, Any]]:
        if len(content) > settings.max_upload_bytes:
            raise ValueError(f"Dataset exceeds maximum allowed size of {settings.max_upload_bytes // (1024 * 1024)} MB.")

        text = content.decode("utf-8-sig", errors="replace").strip()
        if not text:
            return []

        ext = (filename or "").lower().rsplit(".", 1)[-1] if "." in (filename or "") else ""

        if ext == "json" or (ext == "" and text.startswith(("[", "{"))):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    rows = parsed.get("events") or parsed.get("data") or parsed.get("rows") or [parsed]
                elif isinstance(parsed, list):
                    rows = parsed
                else:
                    raise ValueError("JSON dataset must be an array of objects or an object containing 'events'.")
            except json.JSONDecodeError:
                # Fallback to JSONL if multi-line JSON objects
                rows = [json.loads(line) for line in text.splitlines() if line.strip()]
        elif ext == "jsonl":
            rows = [json.loads(line) for line in text.splitlines() if line.strip()]
        else:
            delimiter = "\t" if ext == "tsv" else ","
            reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
            rows = list(reader)

        if len(rows) > settings.max_dataset_rows:
            raise ValueError(f"Dataset exceeds maximum row limit of {settings.max_dataset_rows}.")

        return [r for r in rows if isinstance(r, dict)]

    def _resolve_mapping(self, rows: List[Dict[str, Any]], mapping: Optional[ColumnMapping]) -> Dict[str, Optional[str]]:
        if not rows:
            return {k: None for k in FIELD_ALIASES}

        sample_keys = list(rows[0].keys())
        lower_to_orig = {str(k).strip().lower(): k for k in sample_keys}
        resolved: Dict[str, Optional[str]] = {}

        for field_name, aliases in FIELD_ALIASES.items():
            explicit = getattr(mapping, field_name, None) if mapping else None
            if explicit and explicit in sample_keys:
                resolved[field_name] = explicit
                continue
            if explicit and explicit.lower() in lower_to_orig:
                resolved[field_name] = lower_to_orig[explicit.lower()]
                continue

            matched = None
            for alias in aliases:
                if alias in lower_to_orig:
                    matched = lower_to_orig[alias]
                    break
            resolved[field_name] = matched

        return resolved

    def ingest(
        self,
        content: bytes,
        filename: str,
        mapping: Optional[ColumnMapping] = None,
        source_name: Optional[str] = None,
    ) -> Tuple[List[Dict[str, Any]], DatasetFacets]:
        rows = self.parse_raw_bytes(content, filename)
        if not rows:
            return [], DatasetFacets(total_count=0)

        col_map = self._resolve_mapping(rows, mapping)
        default_source = source_name or filename or "Uploaded Dataset"
        seen = set()
        normalized_events: List[Dict[str, Any]] = []

        for row in rows:
            raw_date = str(row.get(col_map["date"], "") or "").strip() if col_map["date"] else ""
            raw_title = str(row.get(col_map["title"], "") or "").strip() if col_map["title"] else ""
            raw_desc = str(row.get(col_map["description"], "") or "").strip() if col_map["description"] else ""

            if not raw_title and not raw_desc:
                continue
            if not raw_title:
                raw_title = raw_desc[:65].rsplit(" ", 1)[0] if len(raw_desc) > 65 else raw_desc
            if not raw_desc:
                raw_desc = raw_title

            date_input = raw_date or raw_desc
            date_normalized, _ = normalize_date_string(date_input)

            dedup_key = (date_normalized, raw_title.lower())
            if dedup_key in seen:
                continue
            seen.add(dedup_key)

            people = _split_list_field(row.get(col_map["people"])) if col_map["people"] else []
            if not people:
                people = [
                    m for m in PROPER_NOUN_RE.findall(raw_desc)
                    if m.lower() not in SKIP_PROPER_NOUNS
                ][:4]

            locations = _split_list_field(row.get(col_map["locations"])) if col_map["locations"] else []
            if not locations:
                loc_match = LOCATION_RE.search(raw_desc)
                if loc_match:
                    locations = [loc_match.group(1)]

            sources = _split_list_field(row.get(col_map["source"])) if col_map["source"] else [default_source]
            if not sources:
                sources = [default_source]

            normalized_events.append({
                "id": str(uuid.uuid4()),
                "title": raw_title,
                "description": raw_desc,
                "date_normalized": date_normalized,
                "raw_date_string": raw_date or date_normalized,
                "people": people,
                "locations": locations,
                "sources": sources,
                "related_to": None,
            })

        # Chronological sort (BCE negative years before CE)
        normalized_events.sort(key=lambda ev: date_sort_key(ev["date_normalized"]))

        # Causal / entity linking between consecutive events
        for i in range(1, len(normalized_events)):
            prev = normalized_events[i - 1]
            curr = normalized_events[i]
            has_causal = bool(CAUSAL_PATTERN.search(curr["description"]))
            shared_actor = bool(set(curr["people"]) & set(prev["people"]))
            shared_loc = bool(set(curr["locations"]) & set(prev["locations"]))
            if has_causal or shared_actor or shared_loc:
                curr["related_to"] = prev["title"]

        facets = self.compute_facets(normalized_events)
        return normalized_events, facets

    def compute_facets(self, events: List[Dict[str, Any]]) -> DatasetFacets:
        years = []
        actor_counts: Counter = Counter()
        location_counts: Counter = Counter()

        for ev in events:
            y, _, _ = date_sort_key(ev.get("date_normalized", ""))
            if y != 999999:
                years.append(y)
            for p in ev.get("people", []):
                actor_counts[p] += 1
            for loc in ev.get("locations", []):
                location_counts[loc] += 1

        return DatasetFacets(
            total_count=len(events),
            min_year=min(years) if years else None,
            max_year=max(years) if years else None,
            available_actors=[a for a, _ in actor_counts.most_common(25)],
            available_locations=[l for l, _ in location_counts.most_common(25)],
        )

    def filter_and_paginate(
        self,
        events: List[Dict[str, Any]],
        q: Optional[str] = None,
        start_year: Optional[int] = None,
        end_year: Optional[int] = None,
        actor: Optional[str] = None,
        location: Optional[str] = None,
        page: int = 1,
        page_size: int = 25,
    ) -> Tuple[List[ChronoEvent], int]:
        filtered = events

        if q:
            q_lower = q.strip().lower()
            filtered = [
                ev for ev in filtered
                if q_lower in ev.get("title", "").lower()
                or q_lower in ev.get("description", "").lower()
            ]

        if start_year is not None or end_year is not None:
            year_filtered = []
            for ev in filtered:
                y, _, _ = date_sort_key(ev.get("date_normalized", ""))
                if y == 999999:
                    continue
                if start_year is not None and y < start_year:
                    continue
                if end_year is not None and y > end_year:
                    continue
                year_filtered.append(ev)
            filtered = year_filtered

        if actor:
            actor_lower = actor.strip().lower()
            filtered = [
                ev for ev in filtered
                if any(actor_lower in p.lower() for p in ev.get("people", []))
            ]

        if location:
            loc_lower = location.strip().lower()
            filtered = [
                ev for ev in filtered
                if any(loc_lower in loc.lower() for loc in ev.get("locations", []))
            ]

        total = len(filtered)
        start_idx = max(0, (page - 1) * page_size)
        end_idx = start_idx + page_size
        page_items = [ChronoEvent(**ev) for ev in filtered[start_idx:end_idx]]
        return page_items, total


dataset_ingestor = DatasetIngestor()

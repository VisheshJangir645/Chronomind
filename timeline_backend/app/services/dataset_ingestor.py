import csv
import io
import json
import uuid
from collections import Counter
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.core.config import settings
from app.schemas import ChronoEvent, ColumnMapping, ConfidenceMetrics, DatasetFacets
from app.services.date_normalizer import date_sort_key, normalize_date_string
from app.services.wiki_retriever import CAUSAL_PATTERN, LOCATION_RE, PROPER_NOUN_RE, SKIP_PROPER_NOUNS


FIELD_ALIASES = {
    "date": ("date", "year", "timestamp", "when", "time", "date_normalized", "raw_date_string", "period", "era"),
    "title": ("title", "event", "headline", "name", "subject", "heading", "topic", "label"),
    "description": ("description", "summary", "details", "narrative", "text", "body", "notes", "outcome", "context"),
    "people": ("people", "actors", "persons", "figures", "person", "actor", "leader", "leaders", "participants"),
    "locations": ("locations", "location", "place", "region", "country", "city", "territory", "site"),
    "source": ("source", "sources", "reference", "citation", "origin", "archive"),
}

SUBSTRING_HINTS = {
    "date": ("date", "year", "time", "period", "era", "century"),
    "title": ("title", "event", "name", "headline", "subject", "topic"),
    "description": ("desc", "summary", "detail", "narrative", "note", "text", "outcome", "info"),
    "people": ("people", "person", "actor", "leader", "figure", "author", "who", "participant"),
    "locations": ("loc", "place", "city", "country", "region", "where", "site"),
    "source": ("source", "ref", "cit", "origin", "url"),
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


def _flatten_record(record: Dict[str, Any], prefix: str = "") -> Dict[str, Any]:
    """Flatten nested JSON objects so any DB/API export can be mapped uniformly."""
    flat: Dict[str, Any] = {}
    for key, value in record.items():
        if key is None:
            continue
        k = f"{prefix}.{key}" if prefix else str(key).strip()
        if isinstance(value, dict):
            nested = _flatten_record(value, prefix=k)
            flat.update(nested)
        else:
            flat[k] = value
    return flat


def _extract_record_list(parsed: Any) -> List[Dict[str, Any]]:
    """Dynamically extract a list of row dicts from arbitrary JSON/DB export structures."""
    if isinstance(parsed, list):
        return [r for r in parsed if isinstance(r, dict)]

    if isinstance(parsed, dict):
        # 1. Check direct list-of-dicts values or nested tables (e.g. {"records": [...]})
        best_list: List[Dict[str, Any]] = []
        for val in parsed.values():
            if isinstance(val, list) and val and all(isinstance(x, dict) for x in val):
                if len(val) > len(best_list):
                    best_list = val
            elif isinstance(val, dict):
                nested = _extract_record_list(val)
                if len(nested) > len(best_list):
                    best_list = nested

        # 2. Dict-of-dicts keyed by ID (e.g. {"ev_1": {...}, "ev_2": {...}})
        dict_values = [v for v in parsed.values() if isinstance(v, dict)]
        if len(dict_values) > len(best_list) and len(dict_values) > 1:
            return dict_values

        if best_list:
            return best_list

        return [parsed]

    raise ValueError("Dataset must contain structured records (CSV/TSV rows or JSON objects).")


class DatasetIngestor:
    """
    Schema-agnostic historical dataset ingestor supporting CSV, TSV, JSON, and JSONL.
    Dynamically flattens nested records, infers columns via header aliases + content heuristics,
    preserves unmapped fields as key_facts, and computes ConfidenceMetrics & DatasetFacets.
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
                rows = _extract_record_list(parsed)
            except json.JSONDecodeError:
                rows = [json.loads(line) for line in text.splitlines() if line.strip()]
        elif ext == "jsonl":
            rows = [json.loads(line) for line in text.splitlines() if line.strip()]
        else:
            # Sniff CSV/TSV/semicolon/pipe delimiters dynamically
            sample = "\n".join(text.splitlines()[:5])
            delimiter = "\t" if ext == "tsv" else ","
            if ext != "tsv":
                try:
                    dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
                    delimiter = dialect.delimiter
                except csv.Error:
                    delimiter = ","
            reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
            rows = list(reader)

        if len(rows) > settings.max_dataset_rows:
            raise ValueError(f"Dataset exceeds maximum row limit of {settings.max_dataset_rows}.")

        return [_flatten_record(r) for r in rows if isinstance(r, dict)]

    def _collect_columns(self, rows: List[Dict[str, Any]]) -> List[str]:
        cols: List[str] = []
        seen = set()
        for row in rows[:25]:
            for k in row.keys():
                if k not in seen:
                    seen.add(k)
                    cols.append(k)
        return cols

    def _resolve_mapping(
        self, rows: List[Dict[str, Any]], mapping: Optional[ColumnMapping]
    ) -> Tuple[Dict[str, Optional[str]], List[str]]:
        all_cols = self._collect_columns(rows)
        if not all_cols:
            return {k: None for k in FIELD_ALIASES}, []

        lower_to_orig = {c.lower(): c for c in all_cols}
        resolved: Dict[str, Optional[str]] = {}
        used_cols = set()

        for field_name, aliases in FIELD_ALIASES.items():
            explicit = getattr(mapping, field_name, None) if mapping else None
            if explicit and explicit in all_cols:
                resolved[field_name] = explicit
                used_cols.add(explicit)
                continue
            if explicit and explicit.lower() in lower_to_orig:
                col = lower_to_orig[explicit.lower()]
                resolved[field_name] = col
                used_cols.add(col)
                continue

            # 1. Exact alias match
            matched = None
            for alias in aliases:
                if alias in lower_to_orig and lower_to_orig[alias] not in used_cols:
                    matched = lower_to_orig[alias]
                    break

            # 2. Substring header match (e.g. "event_name", "start_year", "meta.date")
            if matched is None:
                hints = SUBSTRING_HINTS[field_name]
                for col in all_cols:
                    if col in used_cols:
                        continue
                    col_l = col.lower()
                    if any(h in col_l for h in hints):
                        matched = col
                        break

            resolved[field_name] = matched
            if matched:
                used_cols.add(matched)

        # 3. Content-based heuristic fallback for opaque headers (e.g. col1, col2, col3)
        sample_rows = rows[:20]
        if resolved["date"] is None:
            best_date_col = None
            best_hits = 0
            for col in all_cols:
                if col in used_cols:
                    continue
                hits = sum(1 for r in sample_rows if normalize_date_string(str(r.get(col, "") or ""))[1] is not None)
                if hits > best_hits and hits >= max(1, len(sample_rows) // 3):
                    best_hits = hits
                    best_date_col = col
            if best_date_col:
                resolved["date"] = best_date_col
                used_cols.add(best_date_col)

        remaining_text_cols = [
            col for col in all_cols
            if col not in used_cols
            and any(isinstance(r.get(col), str) and str(r.get(col)).strip() for r in sample_rows)
        ]

        if remaining_text_cols:
            avg_lengths = {
                col: sum(len(str(r.get(col, "") or "")) for r in sample_rows) / len(sample_rows)
                for col in remaining_text_cols
            }
            if resolved["description"] is None:
                longest_col = max(remaining_text_cols, key=lambda c: avg_lengths[c])
                resolved["description"] = longest_col
                used_cols.add(longest_col)
                remaining_text_cols.remove(longest_col)

            if resolved["title"] is None and remaining_text_cols:
                # Prefer title-like columns (>= 8 chars avg) over short status/enum tags
                title_candidates = [c for c in remaining_text_cols if avg_lengths[c] >= 8] or remaining_text_cols
                chosen_title = min(title_candidates, key=lambda c: avg_lengths[c])
                resolved["title"] = chosen_title
                used_cols.add(chosen_title)

        return resolved, all_cols

    def ingest(
        self,
        content: bytes,
        filename: str,
        mapping: Optional[ColumnMapping] = None,
        source_name: Optional[str] = None,
        on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> Tuple[List[Dict[str, Any]], DatasetFacets]:
        def emit(stage: str, processed: int, total: int, percent: int, message: str) -> None:
            if on_progress is not None:
                on_progress({
                    "stage": stage,
                    "processed": processed,
                    "total": total,
                    "percent": percent,
                    "message": message,
                })

        emit("parsing", 0, 0, 5, f"Parsing {filename or 'dataset'}...")
        rows = self.parse_raw_bytes(content, filename)
        if not rows:
            emit("complete", 0, 0, 100, "No rows found.")
            return [], DatasetFacets(total_count=0)

        total_rows = len(rows)
        col_map, all_cols = self._resolve_mapping(rows, mapping)
        emit(
            "schema",
            0,
            total_rows,
            15,
            f"Inferred {len(all_cols)} columns across {total_rows:,} rows...",
        )
        mapped_cols = {c for c in col_map.values() if c is not None}
        default_source = source_name or filename or "Uploaded Dataset"
        seen = set()
        normalized_events: List[Dict[str, Any]] = []
        progress_step = max(1, total_rows // 20)
        last_resolved_year: Optional[int] = None

        for idx, row in enumerate(rows, start=1):
            raw_date = str(row.get(col_map["date"], "") or "").strip() if col_map["date"] else ""
            raw_title = str(row.get(col_map["title"], "") or "").strip() if col_map["title"] else ""
            raw_desc = str(row.get(col_map["description"], "") or "").strip() if col_map["description"] else ""

            # Last-resort fallback: join non-empty string values if no text column was mapped
            if not raw_title and not raw_desc:
                fallback_vals = [str(v).strip() for v in row.values() if v is not None and str(v).strip()]
                if not fallback_vals:
                    continue
                raw_title = fallback_vals[0][:65]
                raw_desc = " — ".join(fallback_vals)

            if not raw_title:
                raw_title = raw_desc[:65].rsplit(" ", 1)[0] if len(raw_desc) > 65 else raw_desc
            if not raw_desc:
                raw_desc = raw_title

            date_input = raw_date or raw_desc
            date_normalized, resolved_year = normalize_date_string(
                date_input, anchor_year=last_resolved_year
            )
            if resolved_year is not None:
                last_resolved_year = resolved_year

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

            # Preserve unmapped database columns as structured key_facts
            key_facts: List[str] = []
            for col in all_cols:
                if col in mapped_cols:
                    continue
                val = row.get(col)
                if val is not None and str(val).strip():
                    key_facts.append(f"{col}: {str(val).strip()[:120]}")
                if len(key_facts) >= 4:
                    break

            unique_sources = len(set(sources))
            source_agreement = 1.0 - (1.0 / (unique_sources + 1))
            temporal_consistency = (
                0.40 if date_normalized == "Unknown"
                else (0.75 if date_normalized.endswith("-01-01") else 1.0)
            )
            model_prob = 0.90 if (col_map["date"] and col_map["title"]) else 0.72
            overall = round(min(max((model_prob * 0.4) + (source_agreement * 0.4) + (temporal_consistency * 0.2), 0.0), 1.0), 3)

            confidence = ConfidenceMetrics(
                overall_score=overall,
                model_probability=round(model_prob, 3),
                source_agreement=round(source_agreement, 3),
                temporal_consistency=round(temporal_consistency, 3),
            ).model_dump()

            normalized_events.append({
                "id": str(uuid.uuid4()),
                "title": raw_title,
                "description": raw_desc,
                "date_normalized": date_normalized,
                "raw_date_string": raw_date or date_normalized,
                "people": people,
                "locations": locations,
                "sources": sources,
                "key_facts": key_facts,
                "confidence": confidence,
                "relevance_score": round(min(1.0, 0.5 + (0.1 * len(people)) + (0.1 if locations else 0.0)), 3),
                "related_to": None,
            })

            if idx % progress_step == 0 or idx == total_rows:
                pct = 15 + int((idx / total_rows) * 75)
                emit("processing", idx, total_rows, pct, f"Processing {idx:,} / {total_rows:,} rows...")

        emit("indexing", total_rows, total_rows, 95, f"Sorting & linking {len(normalized_events):,} events...")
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

        facets = self.compute_facets(normalized_events, detected_columns=all_cols)
        emit("complete", total_rows, total_rows, 100, f"Indexed {len(normalized_events):,} events.")
        return normalized_events, facets

    def compute_facets(
        self, events: List[Dict[str, Any]], detected_columns: Optional[List[str]] = None
    ) -> DatasetFacets:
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
            detected_columns=detected_columns or [],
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

import asyncio
import logging
import re
import urllib.parse
from collections import Counter
from difflib import SequenceMatcher
from typing import Dict, List, Optional, Tuple

import httpx

from app.core.config import settings
from app.services.cache import CacheBackend, InMemoryTTLCache
from app.services.date_normalizer import extract_full_date, extract_year_info

logger = logging.getLogger(__name__)


# ============================================================
# NOISE PATTERNS — sentences matching these are REJECTED
# ============================================================
NOISE_REGEXES = [
    re.compile(pat) for pat in (
        # Academic / editorial content
        r'(?i)\bfurther\s+reading\b', r'(?i)\bsee\s+also\b', r'(?i)\breferences\b',
        r'(?i)\bbibliography\b', r'(?i)\bexternal\s+links\b', r'(?i)\bnotes\s+and\b',
        r'(?i)\badvanced\s+stud', r'(?i)\bresearch\s+area', r'(?i)\bhistoriograph',
        r'(?i)\bfor\s+more\s+information\b', r'(?i)\baccording\s+to\s+some\s+scholars\b',
        r'(?i)\bhas\s+been\s+(widely\s+)?debated\b', r'(?i)\bscholarship\s+on\b',
        # Category / classification noise
        r'(?i)\bis\s+a\s+(sub)?field\b', r'(?i)\bis\s+a\s+branch\s+of\b',
        r'(?i)\brefers\s+to\s+the\s+study\b', r'(?i)\bis\s+defined\s+as\b',
        r'(?i)\bthe\s+term\s+.+\s+refers\b', r'(?i)\bis\s+an?\s+(academic|literary)\b',
        # Page structure noise
        r'^=+', r'^\d+\.\s', r'^\^', r'^\[edit\]',
    )
]

# ============================================================
# ACTION VERBS & CAUSAL CONNECTORS (precompiled with word boundaries)
# ============================================================
ACTION_VERBS = (
    'invaded', 'declared', 'signed', 'defeated', 'captured', 'conquered',
    'assassinated', 'founded', 'established', 'abolished', 'surrendered',
    'launched', 'overthrew', 'annexed', 'bombed', 'massacred', 'revolted',
    'marched', 'blockaded', 'ratified', 'proclaimed', 'occupied', 'liberated',
    'negotiated', 'mobilized', 'attacked', 'retreated', 'collapsed', 'erupted',
    'enacted', 'outlawed', 'crowned', 'deposed', 'exiled', 'unified',
    'partitioned', 'intervened', 'broke out', 'began', 'ended', 'fell',
    'elected', 'appointed', 'resigned', 'died', 'born', 'discovered',
    'published', 'arrived', 'sailed', 'led', 'fought', 'won', 'lost',
    'withdrew', 'expelled', 'formed', 'dissolved', 'adopted', 'rejected',
    'succeeded', 'triggered', 'sparked', 'caused', 'resulted', 'killed', 'executed',
)
ACTION_PATTERN = re.compile(r'\b(?:' + '|'.join(re.escape(v) for v in ACTION_VERBS) + r')\b', re.IGNORECASE)

CAUSAL_KEYWORDS = (
    'led to', 'resulted in', 'triggered', 'caused', 'sparked',
    'in response to', 'as a result', 'consequently', 'therefore',
    'following', 'due to', 'because of', 'paved the way',
    'contributed to', 'culminated in', 'preceded', 'provoked',
    'in retaliation', 'after the', 'which led', 'this led',
)
CAUSAL_PATTERN = re.compile(r'\b(?:' + '|'.join(re.escape(k) for k in CAUSAL_KEYWORDS) + r')\b', re.IGNORECASE)

# Precompiled extraction regexes
SENTENCE_SPLIT_RE = re.compile(r'(?<=[.!?])\s+')
WORD_RE = re.compile(r'\b[a-z]{3,}\b')
PROPER_NOUN_RE = re.compile(r'\b([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})*)\b')
LOCATION_RE = re.compile(r'(?:in|at|near|from|to)\s+(?:the\s+)?([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)')
NAMED_EVENT_RE = re.compile(
    r'((?:Battle|Treaty|Siege|Fall|Declaration|Invasion|Conquest|Revolt|Revolution|'
    r'Assassination|Execution|Coronation|Abdication|Annexation|Partition|Armistice|'
    r'Massacre|Liberation|Occupation|Bombing|Conference)\s+of\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)'
)
NAMED_MOVEMENT_RE = re.compile(
    r'((?:The\s+)?[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\s+(?:War|Revolution|Rebellion|Uprising|Movement|Crisis|Pact|Act|Reform))'
)

SKIP_PROPER_NOUNS = frozenset({
    'the', 'this', 'that', 'these', 'those', 'after', 'before', 'during',
    'however', 'although', 'meanwhile', 'furthermore', 'moreover',
    'january', 'february', 'march', 'april', 'may', 'june',
    'july', 'august', 'september', 'october', 'november', 'december',
    'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday',
    'many', 'several', 'some', 'most', 'both', 'early', 'late', 'mid',
    'world', 'war', 'treaty', 'battle', 'empire', 'republic', 'century', 'era',
    'bce', 'ce', 'ad', 'bc',
})

SKIP_LOCATIONS = frozenset({
    'january', 'february', 'march', 'april', 'may', 'june',
    'july', 'august', 'september', 'october', 'november', 'december',
    'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday',
    'world', 'war', 'treaty', 'battle', 'century', 'era', 'time', 'order',
    'addition', 'response', 'part', 'total', 'general', 'particular',
})


class WikiRetriever:
    """
    Async Wikipedia retriever with 5-stage pipeline and shared CacheBackend:
    FETCH -> CLEAN -> EXTRACT -> SCORE & VALIDATE -> ENRICH
    """
    BASE_URL = "https://en.wikipedia.org/api/rest_v1"
    SEARCH_URL = "https://en.wikipedia.org/w/api.php"
    USER_AGENT = "ChronoMind/3.1 (https://github.com/VisheshJangir645/Chronomind)"

    def __init__(self, cache: Optional[CacheBackend] = None):
        self.cache: CacheBackend = cache or InMemoryTTLCache(
            default_ttl=settings.cache_ttl_seconds,
            max_entries=settings.max_cache_entries,
        )
        self._client: Optional[httpx.AsyncClient] = None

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

    async def fetch_historical_data(self, query: str) -> Dict:
        cache_key = f"wiki:{query.strip().lower()}"
        cached = await self.cache.get(cache_key)
        if cached is not None:
            logger.info(f"WikiRetriever: Cache hit for '{query}'")
            return cached

        logger.info(f"WikiRetriever: Processing query '{query}'")

        title = await self._search_title(query)
        if not title:
            return {"events": [], "summary": "", "thumbnail": None}

        summary_data, full_text, images = await asyncio.gather(
            self._fetch_summary(title),
            self._fetch_full_text(title),
            self._fetch_images(title),
        )

        clean_paragraphs = self._stage_clean(full_text)
        candidates = self._stage_extract(clean_paragraphs)
        scored = self._stage_score(candidates, query, title)
        validated = self._stage_validate(scored)
        enriched = self._stage_enrich(validated, clean_paragraphs)

        logger.info(f"Pipeline: {len(candidates)} candidates -> {len(validated)} validated -> {len(enriched)} enriched")

        result = {
            "topic": title,
            "summary": summary_data.get("extract", ""),
            "thumbnail": summary_data.get("thumbnail", {}).get("source"),
            "events": enriched,
            "images": images,
        }

        await self.cache.set(cache_key, result, ttl_seconds=settings.cache_ttl_seconds)
        return result

    # =================================================================
    # STAGE 1: NOISE CLEANING
    # =================================================================
    def _stage_clean(self, text: str) -> List[str]:
        """Remove academic noise, section headers, and non-event content."""
        if not text:
            return []

        clean = []
        for para in text.split('\n'):
            para = para.strip()
            if len(para) < 40 or para.startswith('=='):
                continue
            if any(rx.search(para) for rx in NOISE_REGEXES):
                continue
            clean.append(para)
        return clean

    # =================================================================
    # STAGE 2: CANDIDATE EXTRACTION
    # =================================================================
    def _stage_extract(self, paragraphs: List[str]) -> List[Dict]:
        """Extract candidate events: sentences with valid historical years."""
        candidates = []
        seen_descriptions = set()

        for para in paragraphs:
            for sentence in SENTENCE_SPLIT_RE.split(para):
                sentence = sentence.strip()
                if len(sentence) < 40 or len(sentence) > 600:
                    continue

                year_info = self._extract_year_info(sentence)
                if not year_info:
                    continue

                year_str, year_int, is_bce = year_info

                norm = ' '.join(sentence.lower().split())
                if norm in seen_descriptions:
                    continue
                seen_descriptions.add(norm)

                candidates.append({
                    "date": self._extract_full_date(sentence, year_str, is_bce),
                    "year": f"-{year_str}" if is_bce else year_str,
                    "year_int": year_int,
                    "raw_sentence": sentence,
                    "actors": self._extract_proper_nouns(sentence),
                    "location": self._extract_location(sentence),
                })

        return candidates

    # =================================================================
    # STAGE 3: RELEVANCE SCORING
    # =================================================================
    def _stage_score(self, candidates: List[Dict], query: str, topic: str) -> List[Dict]:
        """Score each candidate on 4 dimensions, producing a 0.0-1.0 relevance score."""
        key_terms = set(WORD_RE.findall(query.lower())) | set(WORD_RE.findall(topic.lower()))

        for cand in candidates:
            sentence = cand["raw_sentence"]
            sent_words = set(WORD_RE.findall(sentence.lower()))

            sem_score = min(len(sent_words & key_terms) / len(key_terms), 1.0) if key_terms else 0.0
            has_action = bool(ACTION_PATTERN.search(sentence))
            has_causal = bool(CAUSAL_PATTERN.search(sentence))

            cand["has_action"] = has_action
            cand["has_causal"] = has_causal

            action_score = 0.25 if has_action else 0.0
            causal_score = 0.20 if has_causal else 0.0
            entity_score = min(len(cand["actors"]) * 0.07, 0.20)
            length_penalty = -0.15 if len(sentence) < 60 else 0.0

            total = sem_score + action_score + causal_score + entity_score + length_penalty
            cand["relevance_score"] = round(max(0.0, min(total, 1.0)), 3)

        candidates.sort(key=lambda c: c["relevance_score"], reverse=True)
        return candidates

    # =================================================================
    # STAGE 4: VALIDATION & FILTERING
    # =================================================================
    def _stage_validate(self, scored: List[Dict]) -> List[Dict]:
        """Keep only concrete historical events above threshold with an action verb."""
        RELEVANCE_THRESHOLD = 0.15
        validated = []
        year_counts: Counter = Counter()

        for cand in scored:
            if cand["relevance_score"] < RELEVANCE_THRESHOLD:
                continue
            if not cand.get("has_action", bool(ACTION_PATTERN.search(cand["raw_sentence"]))):
                continue

            year = cand["year"]
            if year_counts[year] >= 2:
                continue
            year_counts[year] += 1
            validated.append(cand)

        validated.sort(key=lambda e: (e.get("year_int", 0), e["date"]))
        return validated[:10]

    # =================================================================
    # STAGE 5: ENRICHMENT
    # =================================================================
    def _stage_enrich(self, validated: List[Dict], paragraphs: List[str]) -> List[Dict]:
        """Expand each event with surrounding context, smart title, and verified causal links."""
        enriched = []

        for i, event in enumerate(validated):
            raw = event["raw_sentence"]
            year = event["year"]

            context_sentences = self._gather_context(raw, paragraphs, year)
            description = self._build_rich_description(raw, context_sentences)
            title = self._generate_smart_title(raw, event["actors"])

            related_to = None
            if i > 0:
                prev = enriched[-1]
                has_causal = event.get("has_causal", bool(CAUSAL_PATTERN.search(raw)))
                shared_actors = bool(set(event["actors"]) & set(prev.get("people", [])))
                shared_loc = bool(event.get("location") and event.get("location") == prev.get("location"))
                if has_causal or shared_actors or shared_loc:
                    related_to = prev["title"]

            enriched.append({
                "date": event["date"],
                "title": title,
                "description": description,
                "people": event["actors"],
                "location": event.get("location"),
                "relevance_score": event["relevance_score"],
                "related_to": related_to,
            })

        return enriched

    def _gather_context(self, raw_sentence: str, paragraphs: List[str], year: str) -> List[str]:
        """Find neighboring or same-year sentences in the source text for enrichment."""
        context = []
        raw_prefix = raw_sentence[:50].lower()
        raw_short = raw_prefix[:30]

        for para in paragraphs:
            if raw_prefix in para.lower():
                all_sents = SENTENCE_SPLIT_RE.split(para)
                for j, s in enumerate(all_sents):
                    if raw_short in s.lower():
                        start = max(0, j - 2)
                        end = min(len(all_sents), j + 3)
                        context = [sent.strip() for sent in all_sents[start:end] if sent.strip() != raw_sentence.strip()]
                        break
                break

        if len(context) < 2:
            year_token = year.lstrip('-')
            for para in paragraphs:
                if year_token in para and raw_short not in para.lower():
                    for s in SENTENCE_SPLIT_RE.split(para):
                        if year_token in s and len(s) > 40:
                            context.append(s.strip())
                            if len(context) >= 3:
                                break
                    if len(context) >= 3:
                        break

        return context[:4]

    def _build_rich_description(self, raw_sentence: str, context: List[str]) -> str:
        """Synthesize a 1-4 sentence description from the raw event + unique context."""
        parts = [raw_sentence.strip()]
        raw_lower = raw_sentence.lower()

        for ctx in context:
            ctx = ctx.strip()
            if len(ctx) < 30:
                continue
            if SequenceMatcher(None, raw_lower, ctx.lower()).ratio() > 0.7:
                continue
            parts.append(ctx)
            if len(parts) >= 4:
                break

        return ' '.join(parts)

    def _generate_smart_title(self, sentence: str, actors: List[str]) -> str:
        """Generate a concise event title from named events, movements, or actor+action."""
        named_event = NAMED_EVENT_RE.search(sentence)
        if named_event:
            return named_event.group(1)

        named_movement = NAMED_MOVEMENT_RE.search(sentence)
        if named_movement:
            return named_movement.group(1)

        if actors:
            match = ACTION_PATTERN.search(sentence)
            if match:
                start = max(0, match.start() - 20)
                end = min(match.end() + 30, len(sentence))
                title_candidate = re.sub(r'^[^A-Z]*', '', sentence[start:end].strip())
                if len(title_candidate) > 10:
                    return title_candidate[:60].rsplit(' ', 1)[0] if len(title_candidate) > 60 else title_candidate

        clause = sentence.split(',')[0].split(';')[0]
        return clause[:62] + '...' if len(clause) > 65 else clause

    # =================================================================
    # WIKIPEDIA ASYNC API HELPERS
    # =================================================================
    async def _fetch_json(self, url: str, timeout: float = 10.0) -> Dict:
        client = await self._get_client()
        resp = await client.get(url, timeout=timeout)
        resp.raise_for_status()
        return resp.json()

    async def _search_title(self, query: str) -> Optional[str]:
        params = urllib.parse.urlencode({
            "action": "query", "list": "search",
            "srsearch": query, "srlimit": 1, "format": "json",
        })
        try:
            data = await self._fetch_json(f"{self.SEARCH_URL}?{params}")
            results = data.get("query", {}).get("search", [])
            return results[0]["title"] if results else None
        except Exception as e:
            logger.error(f"Search failed: {e}")
            return None

    async def _fetch_summary(self, title: str) -> Dict:
        encoded = urllib.parse.quote(title, safe='')
        try:
            return await self._fetch_json(f"{self.BASE_URL}/page/summary/{encoded}")
        except Exception as e:
            logger.error(f"Summary fetch failed: {e}")
            return {}

    async def _fetch_full_text(self, title: str) -> str:
        params = urllib.parse.urlencode({
            "action": "query", "titles": title,
            "prop": "extracts", "explaintext": True,
            "exlimit": 1, "format": "json",
        })
        try:
            data = await self._fetch_json(f"{self.SEARCH_URL}?{params}")
            for pdata in data.get("query", {}).get("pages", {}).values():
                return pdata.get("extract", "")
        except Exception as e:
            logger.error(f"Full text fetch failed: {e}")
        return ""

    async def _fetch_images(self, title: str) -> List[str]:
        params = urllib.parse.urlencode({
            "action": "query", "titles": title,
            "prop": "images", "imlimit": 10, "format": "json",
        })
        candidate_titles = []
        try:
            data = await self._fetch_json(f"{self.SEARCH_URL}?{params}")
            for pdata in data.get("query", {}).get("pages", {}).values():
                for img in pdata.get("images", []):
                    img_title = img.get("title", "")
                    lower = img_title.lower()
                    if any(x in lower for x in ('.svg', 'icon', 'logo', 'commons-logo')):
                        continue
                    if any(x in lower for x in ('.jpg', '.jpeg', '.png')):
                        candidate_titles.append(img_title)
                        if len(candidate_titles) >= 3:
                            break
        except Exception as e:
            logger.error(f"Image fetch failed: {e}")

        if not candidate_titles:
            return []

        urls = await asyncio.gather(*(self._get_image_url(t) for t in candidate_titles))
        return [u for u in urls if u]

    async def _get_image_url(self, image_title: str) -> Optional[str]:
        params = urllib.parse.urlencode({
            "action": "query", "titles": image_title,
            "prop": "imageinfo", "iiprop": "url", "format": "json",
        })
        try:
            data = await self._fetch_json(f"{self.SEARCH_URL}?{params}", timeout=5.0)
            for pdata in data.get("query", {}).get("pages", {}).values():
                info = pdata.get("imageinfo", [{}])
                if info:
                    return info[0].get("url")
        except Exception:
            pass
        return None

    def _extract_year_info(self, sentence: str) -> Optional[Tuple[str, int, bool]]:
        return extract_year_info(sentence)

    def _extract_full_date(self, sentence: str, year: str, is_bce: bool = False) -> str:
        return extract_full_date(sentence, year, is_bce)

    def _extract_proper_nouns(self, sentence: str) -> List[str]:
        return [
            m for m in PROPER_NOUN_RE.findall(sentence)
            if m.lower() not in SKIP_PROPER_NOUNS
            and m.split()[0].lower() not in SKIP_PROPER_NOUNS
        ][:4]

    def _extract_location(self, sentence: str) -> Optional[str]:
        for m in LOCATION_RE.finditer(sentence):
            candidate = m.group(1)
            first_word = candidate.split()[0].lower()
            if candidate.lower() in SKIP_LOCATIONS or first_word in SKIP_LOCATIONS:
                continue
            return candidate
        return None


# Singleton
wiki_retriever = WikiRetriever()

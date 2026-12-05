import asyncio
import os
import sys
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.cache import InMemoryTTLCache
from app.services.wiki_retriever import WikiRetriever


# =====================================================================
# Stage 1: Noise Cleaning
# =====================================================================
def test_stage_clean_filters_noise_headers_and_short_lines():
    retriever = WikiRetriever()
    assert retriever._stage_clean("") == []

    raw_text = "\n".join([
        "Short line.",
        "== Early History ==",
        "See also: Further reading on this historical topic and its historiography.",
        "This term refers to the study of ancient civilizations across regions.",
        "1. First footnote reference with enough length to pass the length check.",
        "In 1789, Parisians stormed the Bastille and sparked the French Revolution across France.",
    ])

    cleaned = retriever._stage_clean(raw_text)
    assert len(cleaned) == 1
    assert "Bastille" in cleaned[0]


# =====================================================================
# Stage 2: Candidate Extraction & Date Parsing
# =====================================================================
def test_extract_year_info_all_eras_and_boundaries():
    retriever = WikiRetriever()

    assert retriever._extract_year_info("Rome was founded in 753 BCE.") == ("0753", -753, True)
    assert retriever._extract_year_info("Julius Caesar died in 44 BC.") == ("0044", -44, True)
    assert retriever._extract_year_info("Constantine ruled in 312 CE.") == ("0312", 312, False)
    assert retriever._extract_year_info("The empire fell in 476.") == ("0476", 476, False)
    assert retriever._extract_year_info("Apollo 11 landed in 1969.") == ("1969", 1969, False)
    assert retriever._extract_year_info("Projected milestone in 2030.") == ("2030", 2030, False)

    assert retriever._extract_year_info("In year 0 BCE nothing happened.") is None
    assert retriever._extract_year_info("In 5000 BCE early settlements existed.") is None
    assert retriever._extract_year_info("Only 50 soldiers marched.") is None
    assert retriever._extract_year_info("Over 100,000 people starved in Paris.") is None
    assert retriever._extract_year_info("In 2099 robots will rule.") is None


def test_extract_full_date_formats():
    retriever = WikiRetriever()

    assert retriever._extract_full_date("Assassinated on March 15, 44 BCE.", "0044", is_bce=True) == "-0044-03-15"
    assert retriever._extract_full_date("Battle fought on 18 June 1815 near Waterloo.", "1815") == "1815-06-18"
    assert retriever._extract_full_date("Signed on July 4, 1776 in Philadelphia.", "1776") == "1776-07-04"
    assert retriever._extract_full_date("In 1945 the war ended.", "1945") == "1945-01-01"


def test_stage_extract_length_bounds_dedup_and_entities():
    retriever = WikiRetriever()
    too_short = "In 1900 he died."
    too_long = "In 1900, " + ("word " * 130) + "ended."
    valid_a = "In 1789, King Louis XVI convened the Estates-General in Versailles."
    valid_dup = "In 1789,   King Louis XVI convened the Estates-General in Versailles."

    candidates = retriever._stage_extract([too_short, too_long, valid_a, valid_dup])
    assert len(candidates) == 1
    assert candidates[0]["year"] == "1789"
    assert candidates[0]["location"] == "Versailles"
    assert "King Louis" in candidates[0]["actors"][0]


# =====================================================================
# Stage 3: Relevance Scoring
# =====================================================================
def test_stage_score_word_boundaries_and_bounds():
    retriever = WikiRetriever()
    candidates = [
        {
            "date": "1900-01-01",
            "year": "1900",
            "year_int": 1900,
            "raw_sentence": "The stubborn king wondered about fellow nobles in 1900.",
            "actors": [],
            "location": None,
        },
        {
            "date": "1914-06-28",
            "year": "1914",
            "year_int": 1914,
            "raw_sentence": "In 1914, Archduke Franz Ferdinand was assassinated in Sarajevo, which led to World War I.",
            "actors": ["Archduke Franz Ferdinand", "Sarajevo", "World War"],
            "location": "Sarajevo",
        },
    ]

    scored = retriever._stage_score(candidates, "World War I", "World War I")
    assert scored[0]["year"] == "1914"
    assert scored[0]["has_action"] is True
    assert scored[0]["has_causal"] is True
    assert 0.0 <= scored[0]["relevance_score"] <= 1.0
    assert scored[1]["has_action"] is False


# =====================================================================
# Stage 4 & 5: Validation & Enrichment
# =====================================================================
def test_stage_validate_filters_caps_and_sorts_bce_before_ce():
    retriever = WikiRetriever()
    scored = [
        {"date": "1800-01-01", "year": "1800", "year_int": 1800, "raw_sentence": "x", "relevance_score": 0.10, "has_action": True},
        {"date": "1801-01-01", "year": "1801", "year_int": 1801, "raw_sentence": "x", "relevance_score": 0.90, "has_action": False},
        {"date": "1914-06-28", "year": "1914", "year_int": 1914, "raw_sentence": "assassinated", "relevance_score": 0.95, "has_action": True},
        {"date": "1914-08-04", "year": "1914", "year_int": 1914, "raw_sentence": "invaded", "relevance_score": 0.85, "has_action": True},
        {"date": "1914-09-05", "year": "1914", "year_int": 1914, "raw_sentence": "fought", "relevance_score": 0.50, "has_action": True},
        {"date": "-0044-03-15", "year": "-0044", "year_int": -44, "raw_sentence": "assassinated", "relevance_score": 0.80, "has_action": True},
        {"date": "0476-09-04", "year": "0476", "year_int": 476, "raw_sentence": "deposed", "relevance_score": 0.75, "has_action": True},
    ]
    for yr in range(1950, 1960):
        scored.append({
            "date": f"{yr}-01-01", "year": str(yr), "year_int": yr,
            "raw_sentence": "signed", "relevance_score": 0.70, "has_action": True,
        })

    validated = retriever._stage_validate(scored)
    assert len(validated) == 10
    assert validated[0]["date"] == "-0044-03-15"
    assert validated[1]["date"] == "0476-09-04"
    assert sum(1 for e in validated if e["year"] == "1914") == 2


def test_stage_enrich_titles_descriptions_and_causal_links():
    retriever = WikiRetriever()
    paragraphs = [
        "Tensions rose across Europe. In 1815, Napoleon was defeated at the Battle of Waterloo in Belgium. His defeat ended the Napoleonic Wars.",
        "In 1969, Apollo 11 landed astronauts on the Moon.",
        "As a result, NASA launched further lunar missions in 1970.",
    ]
    validated = [
        {
            "date": "1815-06-18", "year": "1815", "year_int": 1815,
            "raw_sentence": "In 1815, Napoleon was defeated at the Battle of Waterloo in Belgium.",
            "actors": ["Napoleon"], "location": "Belgium",
            "relevance_score": 0.9, "has_causal": False,
        },
        {
            "date": "1969-07-20", "year": "1969", "year_int": 1969,
            "raw_sentence": "In 1969, Apollo 11 landed astronauts on the Moon.",
            "actors": ["Apollo"], "location": "Moon",
            "relevance_score": 0.8, "has_causal": False,
        },
        {
            "date": "1970-01-01", "year": "1970", "year_int": 1970,
            "raw_sentence": "As a result, NASA launched further lunar missions in 1970.",
            "actors": ["NASA"], "location": None,
            "relevance_score": 0.7, "has_causal": True,
        },
    ]

    enriched = retriever._stage_enrich(validated, paragraphs)
    assert enriched[0]["title"] == "Battle of Waterloo"
    assert "Napoleonic Wars" in enriched[0]["description"]
    assert enriched[0]["related_to"] is None
    assert enriched[1]["related_to"] is None
    assert enriched[2]["related_to"] == enriched[1]["title"]


def test_entity_and_location_filters_skip_months_and_non_places():
    retriever = WikiRetriever()
    sent = "In January 1918, Woodrow Wilson addressed Congress in Washington."
    nouns = retriever._extract_proper_nouns(sent)
    assert "January" not in nouns
    assert "Woodrow Wilson" in nouns
    assert retriever._extract_location(sent) == "Washington"


# =====================================================================
# Async Caching, Parallel Image Filtering & Network Resilience
# =====================================================================
def test_async_fetch_uses_shared_cache_and_handles_missing_title():
    cache = InMemoryTTLCache(default_ttl=60, max_entries=10)
    retriever = WikiRetriever(cache=cache)

    async def run():
        with patch.object(retriever, "_search_title", new=AsyncMock(return_value="French Revolution")) as mock_search, \
             patch.object(retriever, "_fetch_summary", new=AsyncMock(return_value={"extract": "Summary"})), \
             patch.object(retriever, "_fetch_full_text", new=AsyncMock(return_value="")), \
             patch.object(retriever, "_fetch_images", new=AsyncMock(return_value=[])):
            res1 = await retriever.fetch_historical_data("French Revolution")
            res2 = await retriever.fetch_historical_data("  french revolution  ")
            assert mock_search.call_count == 1
            assert res1 == res2

        with patch.object(retriever, "_search_title", new=AsyncMock(return_value=None)):
            empty = await retriever.fetch_historical_data("Nonexistent")
            assert empty == {"events": [], "summary": "", "thumbnail": None}

    asyncio.run(run())


def test_async_fetch_images_filters_svgs_and_icons():
    retriever = WikiRetriever()
    mock_pages_response = {
        "query": {
            "pages": {
                "1": {
                    "images": [
                        {"title": "File:Commons-logo.svg"},
                        {"title": "File:App_icon.png"},
                        {"title": "File:Battle_scene.jpg"},
                        {"title": "File:Portrait.jpeg"},
                    ]
                }
            }
        }
    }

    async def run():
        with patch.object(retriever, "_fetch_json", new=AsyncMock(return_value=mock_pages_response)), \
             patch.object(retriever, "_get_image_url", new=AsyncMock(side_effect=["https://img/battle.jpg", None])):
            return await retriever._fetch_images("Waterloo")

    assert asyncio.run(run()) == ["https://img/battle.jpg"]


def test_wiki_retriever_search_fallback_http_errors_and_close():
    import httpx
    import pytest
    from unittest.mock import MagicMock

    retriever = WikiRetriever()

    async def run():
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        resp_404 = MagicMock(spec=httpx.Response, status_code=404)
        resp_404.raise_for_status.side_effect = httpx.HTTPStatusError("404", request=MagicMock(), response=resp_404)
        resp_ok = MagicMock(spec=httpx.Response, status_code=200)
        resp_ok.json.return_value = {"query": {"search": [{"title": "French Revolution"}]}}
        mock_client.get = AsyncMock(side_effect=[resp_404, resp_ok])
        mock_client.is_closed = False
        mock_client.aclose = AsyncMock()

        with patch.object(retriever, "_get_client", new=AsyncMock(return_value=mock_client)):
            with pytest.raises(httpx.HTTPStatusError):
                await retriever._fetch_json("https://en.wikipedia.org/missing")
            title = await retriever._search_title("French Rev")
            assert title == "French Revolution"

        retriever._client = mock_client
        await retriever.close()
        mock_client.aclose.assert_awaited_once()
        assert retriever._client is None

    asyncio.run(run())

import asyncio
import os
import sys
from unittest.mock import AsyncMock, MagicMock

import httpx

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.cache import InMemoryTTLCache
from app.services.source_aggregator import SourceAggregator
from app.services.sources.base import SourceEvent, SourceProvider, SourceResult
from app.services.sources.loc_provider import LocProvider
from app.services.sources.openalex_provider import OpenAlexProvider
from app.services.sources.wikidata_provider import WikidataProvider, parse_wikidata_timestamp


def _mock_response(payload, status_code: int = 200):
    resp = MagicMock(spec=httpx.Response)
    resp.status_code = status_code
    resp.json.return_value = payload
    resp.raise_for_status = MagicMock()
    return resp


def test_parse_wikidata_timestamp_bce_and_ce():
    assert parse_wikidata_timestamp("-0044-03-15T00:00:00Z") == "-0044-03-15"
    assert parse_wikidata_timestamp("+1789-07-14T00:00:00Z") == "1789-07-14"
    assert parse_wikidata_timestamp("+1947-00-00T00:00:00Z") == "1947-01-01"


def test_wikidata_provider_extracts_events_and_handles_errors():
    provider = WikidataProvider()
    client = AsyncMock(spec=httpx.AsyncClient)

    search_resp = _mock_response({"search": [{"id": "Q1048"}]})
    sparql_resp = _mock_response({
        "results": {
            "bindings": [
                {
                    "itemLabel": {"value": "Assassination of Julius Caesar"},
                    "itemDescription": {"value": "Roman political assassination"},
                    "date": {"value": "-0044-03-15T00:00:00Z"},
                    "locationLabel": {"value": "Rome"},
                    "causeLabel": {"value": "Political rivalry"},
                    "effectLabel": {"value": "Liberators' civil war"},
                }
            ]
        }
    })
    client.get = AsyncMock(side_effect=[search_resp, sparql_resp])

    result = asyncio.run(provider.fetch("Julius Caesar", client))
    assert len(result.events) == 1
    ev = result.events[0]
    assert ev.date_normalized == "-0044-03-15"
    assert ev.locations == ["Rome"]
    assert ev.causes == ["Political rivalry"]
    assert ev.leads_to == ["Liberators' civil war"]

    # Graceful error fallback
    client.get = AsyncMock(side_effect=httpx.ConnectError("offline"))
    empty = asyncio.run(provider.fetch("Julius Caesar", client))
    assert empty.events == []


def test_loc_and_openalex_providers():
    loc = LocProvider()
    openalex = OpenAlexProvider()
    client = AsyncMock(spec=httpx.AsyncClient)

    loc_resp = _mock_response({
        "results": [
            {
                "title": "Declaration of Independence",
                "dates": ["1776-07-04"],
                "description": ["Original broadside printing."],
                "location": ["Philadelphia"],
                "image_url": ["https://loc.gov/img.jpg"],
                "id": "https://www.loc.gov/item/123/",
            }
        ]
    })
    client.get = AsyncMock(return_value=loc_resp)
    loc_res = asyncio.run(loc.fetch("Declaration of Independence", client))
    assert len(loc_res.events) == 1
    assert loc_res.events[0].date_normalized == "1776-07-04"
    assert loc_res.events[0].image_url == "https://loc.gov/img.jpg"
    assert "loc.gov/item/123" in loc_res.events[0].key_facts[0]

    oa_resp = _mock_response({
        "results": [
            {"title": "The French Revolution", "publication_year": 1989, "cited_by_count": 420}
        ]
    })
    client.get = AsyncMock(return_value=oa_resp)
    oa_res = asyncio.run(openalex.fetch("French Revolution", client))
    assert oa_res.scholarly_notes == ["The French Revolution (1989, 420 citations)"]


def test_source_aggregator_corroboration_conflict_and_fault_tolerance():
    class StubProvider(SourceProvider):
        def __init__(self, name: str, result=None, error=None):
            self.name = name
            self._result = result
            self._error = error

        async def fetch(self, query: str, client: httpx.AsyncClient) -> SourceResult:
            if self._error:
                raise self._error
            return self._result

    wiki_res = SourceResult(
        source_name="Wikipedia",
        topic="World War I",
        summary="Global conflict.",
        events=[
            SourceEvent(
                title="Assassination of Archduke Franz Ferdinand",
                description="Assassinated in Sarajevo.",
                date_normalized="1914-06-28",
                raw_date_string="1914-06-28",
                source_name="Wikipedia",
                people=["Archduke Franz Ferdinand"],
                locations=["Sarajevo"],
            )
        ],
    )
    wikidata_res = SourceResult(
        source_name="Wikidata",
        events=[
            SourceEvent(
                title="Assassination of Archduke Franz Ferdinand",
                description="1914 assassination in Sarajevo that triggered WWI.",
                date_normalized="1914-06-29",  # Intentional conflict
                raw_date_string="1914-06-29",
                source_name="Wikidata",
                causes=["July Crisis"],
            )
        ],
    )
    oa_res = SourceResult(
        source_name="OpenAlex",
        scholarly_notes=["The Sleepwalkers (2012, 1200 citations)"],
    )

    cache = InMemoryTTLCache(default_ttl=60, max_entries=10)
    agg = SourceAggregator(cache=cache)
    agg.providers = {
        "wikipedia": StubProvider("wikipedia", result=wiki_res),
        "wikidata": StubProvider("wikidata", result=wikidata_res),
        "loc": StubProvider("loc", error=RuntimeError("LoC timeout")),
        "openalex": StubProvider("openalex", result=oa_res),
    }

    payload = asyncio.run(agg.fetch_aggregated_timeline("World War I"))
    assert payload["topic"] == "World War I"
    assert len(payload["events"]) == 1

    ev = payload["events"][0]
    assert ev["sources"] == ["Wikipedia", "Wikidata"]
    assert ev["conflict_flag"] is True
    assert ev["causes"] == ["July Crisis"]
    assert any("Date discrepancy" in f for f in ev["key_facts"])
    assert ev["confidence"]["source_agreement"] > 0.5
    assert "The Sleepwalkers" in ev["related_context"]

    # Second call hits cache without failing
    cached = asyncio.run(agg.fetch_aggregated_timeline("  world war i  "))
    assert cached == payload


def test_source_aggregator_post_merge_related_to_and_source_subset():
    class StubProvider(SourceProvider):
        def __init__(self, name: str, result: SourceResult):
            self.name = name
            self._result = result

        async def fetch(self, query: str, client: httpx.AsyncClient) -> SourceResult:
            return self._result

    wikidata_res = SourceResult(
        source_name="Wikidata",
        events=[
            SourceEvent(
                title="Treaty of Versailles",
                description="Peace treaty signed in Paris.",
                date_normalized="1919-06-28",
                raw_date_string="1919-06-28",
                source_name="Wikidata",
                locations=["Paris"],
            ),
            SourceEvent(
                title="Paris Peace Conference",
                description="Allied victors met in Paris.",
                date_normalized="1919-01-18",
                raw_date_string="1919-01-18",
                source_name="Wikidata",
                locations=["Paris"],
            ),
        ],
    )
    wiki_res = SourceResult(
        source_name="Wikipedia",
        topic="Should not be called",
        events=[
            SourceEvent(
                title="Unrelated",
                description="Should be filtered out.",
                date_normalized="2000-01-01",
                raw_date_string="2000-01-01",
                source_name="Wikipedia",
            )
        ],
    )

    agg = SourceAggregator(cache=InMemoryTTLCache(default_ttl=60, max_entries=10))
    agg.providers = {
        "wikipedia": StubProvider("wikipedia", wiki_res),
        "wikidata": StubProvider("wikidata", wikidata_res),
        "loc": StubProvider("loc", SourceResult(source_name="Library of Congress")),
        "openalex": StubProvider("openalex", SourceResult(source_name="OpenAlex")),
    }

    payload = asyncio.run(agg.fetch_aggregated_timeline("Versailles", sources=["wikidata"]))
    assert len(payload["events"]) == 2
    # Sorted chronologically: Jan 1919 before Jun 1919
    assert payload["events"][0]["title"] == "Paris Peace Conference"
    assert payload["events"][1]["title"] == "Treaty of Versailles"
    # Shared location ("Paris") triggers post-merge related_to link
    assert payload["events"][1]["related_to"] == "Paris Peace Conference"


def test_wikipedia_provider_adapts_wiki_retriever_and_computes_dynamic_confidence():
    from unittest.mock import patch
    from app.services.sources.wikipedia_provider import WikipediaProvider

    provider = WikipediaProvider()
    client = AsyncMock(spec=httpx.AsyncClient)

    mock_data = {
        "topic": "French Revolution",
        "summary": "A period of radical political and societal change in France.",
        "thumbnail": "https://example.org/thumb.jpg",
        "images": ["https://example.org/img1.jpg"],
        "events": [
            {
                "title": "Storming of the Bastille",
                "description": "Parisians stormed the Bastille.",
                "date": "1789-07-14",
                "people": ["King Louis XVI"],
                "location": "Paris",
                "relevance_score": 0.9,
                "related_to": None,
            },
            {
                "title": "Estates-General",
                "description": "Estates-General convened.",
                "date": "1789-05-05",
                "people": [],
                "location": None,
                "relevance_score": None,
                "related_to": None,
            },
        ],
    }

    with patch("app.services.sources.wikipedia_provider.wiki_retriever.fetch_historical_data", new=AsyncMock(return_value=mock_data)):
        result = asyncio.run(provider.fetch("French Revolution", client))

    assert result.topic == "French Revolution"
    assert result.thumbnail == "https://example.org/thumb.jpg"
    assert len(result.events) == 2
    assert result.events[0].model_probability == 0.9
    assert result.events[0].locations == ["Paris"]
    assert result.events[1].model_probability == 0.75
    assert result.events[1].locations == []

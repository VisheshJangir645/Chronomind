import httpx

from app.services.sources.base import SourceEvent, SourceProvider, SourceResult
from app.services.wiki_retriever import wiki_retriever


class WikipediaProvider(SourceProvider):
    """Adapts WikiRetriever into the SourceProvider interface."""

    name = "wikipedia"

    async def fetch(self, query: str, client: httpx.AsyncClient) -> SourceResult:
        data = await wiki_retriever.fetch_historical_data(query)
        events = [
            SourceEvent(
                title=raw.get("title", "Historical Event"),
                description=raw.get("description", ""),
                date_normalized=raw.get("date", "Unknown"),
                raw_date_string=raw.get("date", ""),
                source_name="Wikipedia",
                people=raw.get("people", []),
                locations=[raw.get("location")] if raw.get("location") else [],
                relevance_score=raw.get("relevance_score"),
                related_to=raw.get("related_to"),
                model_probability=0.85,
            )
            for raw in data.get("events", [])
        ]
        return SourceResult(
            source_name="Wikipedia",
            topic=data.get("topic"),
            summary=data.get("summary"),
            thumbnail=data.get("thumbnail"),
            images=data.get("images", []),
            events=events,
        )

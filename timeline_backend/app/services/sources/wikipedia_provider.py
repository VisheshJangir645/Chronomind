import httpx

from app.services.sources.base import SourceEvent, SourceProvider, SourceResult
from app.services.wiki_retriever import wiki_retriever


class WikipediaProvider(SourceProvider):
    """Adapts WikiRetriever into the SourceProvider interface."""

    name = "wikipedia"

    async def fetch(self, query: str, client: httpx.AsyncClient) -> SourceResult:
        data = await wiki_retriever.fetch_historical_data(query)
        events = []
        for raw in data.get("events", []):
            rel = raw.get("relevance_score")
            model_prob = round(min(max(0.45 + (float(rel) * 0.50), 0.45), 0.98), 3) if rel is not None else 0.75
            events.append(
                SourceEvent(
                    title=raw.get("title", "Historical Event"),
                    description=raw.get("description", ""),
                    date_normalized=raw.get("date", "Unknown"),
                    raw_date_string=raw.get("date", ""),
                    source_name="Wikipedia",
                    people=raw.get("people", []),
                    locations=[raw.get("location")] if raw.get("location") else [],
                    relevance_score=rel,
                    related_to=raw.get("related_to"),
                    model_probability=model_prob,
                )
            )
        return SourceResult(
            source_name="Wikipedia",
            topic=data.get("topic"),
            summary=data.get("summary"),
            thumbnail=data.get("thumbnail"),
            images=data.get("images", []),
            events=events,
        )

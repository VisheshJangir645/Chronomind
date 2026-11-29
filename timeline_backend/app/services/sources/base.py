from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional

import httpx


@dataclass
class SourceEvent:
    """Normalized candidate event returned by any SourceProvider."""

    title: str
    description: str
    date_normalized: str
    raw_date_string: str
    source_name: str
    people: List[str] = field(default_factory=list)
    locations: List[str] = field(default_factory=list)
    causes: List[str] = field(default_factory=list)
    leads_to: List[str] = field(default_factory=list)
    key_facts: List[str] = field(default_factory=list)
    image_url: Optional[str] = None
    related_context: Optional[str] = None
    relevance_score: Optional[float] = None
    related_to: Optional[str] = None
    model_probability: float = 0.85


@dataclass
class SourceResult:
    """Aggregate payload returned by a single SourceProvider."""

    source_name: str
    events: List[SourceEvent] = field(default_factory=list)
    topic: Optional[str] = None
    summary: Optional[str] = None
    thumbnail: Optional[str] = None
    images: List[str] = field(default_factory=list)
    scholarly_notes: List[str] = field(default_factory=list)


class SourceProvider(ABC):
    """Abstract async provider for historical timeline knowledge."""

    name: str

    @abstractmethod
    async def fetch(self, query: str, client: httpx.AsyncClient) -> SourceResult:
        ...

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class WeightedTag(BaseModel):
    tag: str
    weight: int

class EntityEnvelope(BaseModel):
    id: str
    name: str
    geo_lat: float | None = None
    geo_lon: float | None = None
    city_id: str | None = None
    region_id: str | None = None
    description: str | None = None
    taste_tags: list[WeightedTag] = []
    media: list[str] = []
    source_url: str | None = None
    fetched_at: datetime | None = None
    confidence: float | None = None
    # Phase 4: the entity's typed sub-catalogue payload (Attraction.kind_data
    # etc.) -- kept generic here rather than growing this envelope with every
    # domain's fields; consumers (Itinerary Agent) read known keys defensively.
    kind: str | None = None
    extra: dict[str, Any] = {}

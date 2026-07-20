"""Phase 8 §4.1: "Open in Google Maps" list export -- one link per day
(chunked to respect Google Maps' practical waypoint limit on its
key-free, universal directions URL: `api=1` + `origin`/`destination`/
`waypoints`). Uses place-name waypoints (no API key, no geocoding call
needed at export time -- Maps resolves the names itself).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from urllib.parse import quote_plus

from app.models.plan import PlanDocument

# origin + up to 8 intermediate waypoints + destination = 10 stops, comfortably
# inside what Google Maps' consumer directions UI renders without truncating.
MAX_STOPS_PER_LINK = 10


def _chunk(items: list[str], size: int) -> Iterator[list[str]]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


def build_day_maps_links(plan: PlanDocument) -> list[dict[str, Any]]:
    links: list[dict[str, Any]] = []
    for day in plan.days:
        city = day.city_id or ""
        stop_names = [f"{a.name}, {city}".strip(", ") for a in day.activities if not a.is_free_block]
        if len(stop_names) < 2:
            continue
        for chunk_index, chunk in enumerate(_chunk(stop_names, MAX_STOPS_PER_LINK)):
            origin, destination = chunk[0], chunk[-1]
            waypoints = chunk[1:-1]
            query = f"api=1&origin={quote_plus(origin)}&destination={quote_plus(destination)}&travelmode=driving"
            if waypoints:
                query += "&waypoints=" + "|".join(quote_plus(w) for w in waypoints)
            links.append(
                {
                    "day_number": day.day_number,
                    "chunk_index": chunk_index,
                    "stop_count": len(chunk),
                    "maps_url": f"https://www.google.com/maps/dir/?{query}",
                }
            )
    return links

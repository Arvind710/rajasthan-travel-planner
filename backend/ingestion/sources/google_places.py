import json
import os
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord


class GooglePlacesSource:
    name = "google_places"
    tier = 3
    domains = ["attractions", "restaurants", "stays"]

    def discover(self) -> Iterable[FetchTask]:
        CITIES = ["Jaipur", "Udaipur", "Jodhpur", "Jaisalmer", "Pushkar"]
        QUERIES = ["top attractions", "best restaurants", "best hotels"]

        for city in CITIES:
            for q in QUERIES:
                url = f"https://maps.googleapis.com/maps/api/place/textsearch/json?query={urllib.parse.quote(q + ' in ' + city)}"
                yield FetchTask(
                    url=url,
                    metadata={"city": city, "query": q},
                    check_robots=False
                )

    async def fetch(self, task: FetchTask, client: Any) -> RawRecord:
        api_key = os.environ.get("GOOGLE_MAPS_API_KEY")
        if not api_key:
            return RawRecord(self.name, task.url, datetime.now(timezone.utc), 401, {}, "")

        url_with_key = f"{task.url}&key={api_key}"
        resp = await client.get(url_with_key, check_robots=task.check_robots)

        return RawRecord(
            source_name=self.name,
            url=task.url,
            fetched_at=datetime.now(timezone.utc),
            status_code=resp.status_code,
            headers=dict(resp.headers),
            body=resp.text
        )

    def parse(self, raw: RawRecord) -> list[NormalizedRecord]:
        if raw.status_code != 200:
            return []

        try:
            data = json.loads(raw.body)
        except json.JSONDecodeError:
            return []

        city_id = raw.url.split("in%20")[1].lower() if "in%20" in raw.url else "unknown"

        q_type = "attractions"
        if "restaurant" in raw.url:
            q_type = "restaurants"
        elif "hotel" in raw.url:
            q_type = "stays"

        records = []
        for result in data.get("results", []):
            name = result.get("name")
            if not name:
                continue

            import re
            slug = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
            slug = f"{city_id}-google-{slug}"

            geo = result.get("geometry", {}).get("location", {})
            lat = geo.get("lat")
            lon = geo.get("lng")

            rating = result.get("rating")
            user_ratings_total = result.get("user_ratings_total", 0)

            desc = f"Google Places Rating: {rating} ({user_ratings_total} reviews). "
            if result.get("formatted_address"):
                desc += f"Address: {result['formatted_address']}."

            data_dict = {
                "name": name,
                "slug": slug,
                "city_id": city_id,
                "description": desc,
                "geo_lat": lat,
                "geo_lon": lon,
                "confidence": rating if rating else None,
                "source_tier": self.tier,
                "fetched_at": raw.fetched_at,
                "source_url": "https://maps.google.com/?q=" + urllib.parse.quote(name)
            }
            if q_type == "attractions":
                data_dict["kind"] = "other"

            records.append(NormalizedRecord(table_name=q_type, data=data_dict))

        return records

source = GooglePlacesSource()

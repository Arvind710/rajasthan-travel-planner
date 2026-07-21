import json
import os
import re
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord

# Google's price_level (0-4) -> the KB's price_band vocab
# (app/dal/stays.py BANDS_BY_STYLE: budget/mid_range/premium/splurge).
_PRICE_BAND = {0: "budget", 1: "budget", 2: "mid_range", 3: "premium", 4: "splurge"}

# City display name -> KB city_id slug (aligned with osm_overpass city_ids).
_CITIES = {
    "Jaipur": "jaipur",
    "Udaipur": "udaipur",
    "Jodhpur": "jodhpur",
    "Jaisalmer": "jaisalmer",
    "Pushkar": "pushkar",
    "Bikaner": "bikaner",
    "Ajmer": "ajmer",
    "Mount Abu": "mount_abu",
    "Bundi": "bundi",
    "Chittorgarh": "chittorgarh",
    "Kota": "kota",
    "Alwar": "alwar",
    "Mandawa": "mandawa",
    "Ranthambore": "ranthambore",
    "Bharatpur": "bharatpur",
}


class GooglePlacesSource:
    name = "google_places"
    tier = 3
    domains = ["attractions", "restaurants", "stays"]

    def discover(self) -> Iterable[FetchTask]:
        queries = ["top attractions", "best restaurants", "best hotels"]
        for city, city_id in _CITIES.items():
            for q in queries:
                url = (
                    "https://maps.googleapis.com/maps/api/place/textsearch/json?query="
                    + urllib.parse.quote(f"{q} in {city}")
                )
                yield FetchTask(url=url, metadata={"city_id": city_id, "query": q}, check_robots=False)

    async def fetch(self, task: FetchTask, client: Any) -> RawRecord:
        api_key = os.environ.get("GOOGLE_MAPS_API_KEY")
        assert task.metadata is not None
        # Encode the resolved city_id into the stored URL so parse() doesn't
        # have to reverse-engineer it from the (URL-encoded, multi-word) query.
        stored_url = f"{task.url}&cityid={task.metadata['city_id']}"
        if not api_key:
            return RawRecord(self.name, stored_url, datetime.now(timezone.utc), 401, {}, "")

        resp = await client.get(f"{task.url}&key={api_key}", check_robots=task.check_robots)
        return RawRecord(
            source_name=self.name,
            url=stored_url,
            fetched_at=datetime.now(timezone.utc),
            status_code=resp.status_code,
            headers=dict(resp.headers),
            body=resp.text,
        )

    def parse(self, raw: RawRecord) -> list[NormalizedRecord]:
        if raw.status_code != 200:
            return []
        try:
            data = json.loads(raw.body)
        except json.JSONDecodeError:
            return []
        if data.get("status") not in ("OK", "ZERO_RESULTS"):
            return []

        m = re.search(r"cityid=([a-z_]+)", raw.url)
        city_id = m.group(1) if m else "unknown"

        if "restaurant" in raw.url:
            q_type = "restaurants"
        elif "hotel" in raw.url:
            q_type = "stays"
        else:
            q_type = "attractions"

        records = []
        for result in data.get("results", []):
            name = result.get("name")
            if not name:
                continue
            slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
            slug = f"{city_id}-google-{slug}"

            geo = result.get("geometry", {}).get("location", {})
            rating = result.get("rating")
            reviews = result.get("user_ratings_total", 0)
            price_level = result.get("price_level")

            # Structured, verbatim Google signals kept in provenance (Stay /
            # Restaurant have no kind_data column). Ratings power ranking;
            # nothing here is fabricated.
            provenance: dict[str, Any] = {"google_place_id": result.get("place_id")}
            if rating is not None:
                provenance["google_rating"] = rating
                provenance["google_reviews"] = reviews
            if price_level is not None:
                provenance["google_price_level"] = price_level
            if result.get("types"):
                provenance["google_types"] = result["types"]

            desc_parts = []
            if rating is not None:
                desc_parts.append(f"Rated {rating}/5 across {reviews} Google reviews.")
            if result.get("formatted_address"):
                desc_parts.append(result["formatted_address"])

            data_dict: dict[str, Any] = {
                "name": name,
                "slug": slug,
                "city_id": city_id,
                "description": " ".join(desc_parts) or None,
                "geo_lat": geo.get("lat"),
                "geo_lon": geo.get("lng"),
                "confidence": rating,
                "provenance": provenance,
                "source_tier": self.tier,
                "fetched_at": raw.fetched_at,
                "source_url": "https://maps.google.com/?q=" + urllib.parse.quote(name),
            }
            if price_level is not None and q_type in ("stays", "restaurants"):
                data_dict["price_band"] = _PRICE_BAND.get(price_level)
            if q_type == "attractions":
                data_dict["kind"] = "other"

            records.append(NormalizedRecord(table_name=q_type, data=data_dict))

        return records


source = GooglePlacesSource()

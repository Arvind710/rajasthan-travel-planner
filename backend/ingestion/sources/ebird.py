import json
import os
from datetime import datetime, timezone
from typing import Any, Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord


class EBirdSource:
    name = "ebird"
    tier = 3
    domains = ["attractions"]

    # Coordinates for key birding hotspots (e.g. Ranthambore, Keoladeo)
    HOTSPOTS = {
        "ranthambore": (26.0173, 76.5026),
        "bharatpur": (27.1593, 77.5239), # Keoladeo
        "udaipur": (24.5854, 73.7125)
    }

    def discover(self) -> Iterable[FetchTask]:
        for city_id, (lat, lon) in self.HOTSPOTS.items():
            url = f"https://api.ebird.org/v2/data/obs/geo/recent?lat={lat}&lng={lon}&dist=25&maxResults=50"
            yield FetchTask(
                url=url,
                metadata={"city_id": city_id, "lat": lat, "lon": lon},
                check_robots=False
            )

    async def fetch(self, task: FetchTask, client: Any) -> RawRecord:
        api_key = os.environ.get("EBIRD_API_KEY")
        if not api_key:
            return RawRecord(self.name, task.url, datetime.now(timezone.utc), 401, {}, "")

        headers = {"X-eBirdApiToken": api_key}
        resp = await client.get(task.url, headers=headers, check_robots=task.check_robots)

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

        records = []
        lat = float(raw.url.split("lat=")[1].split("&")[0])
        city_id = "unknown"
        for k, v in self.HOTSPOTS.items():
            if abs(v[0] - lat) < 0.01:
                city_id = k
                break

        rare_birds = []
        for obs in data:
            if not obs.get("obsValid", False):
                continue
            name = obs.get("comName")
            if name and name not in rare_birds:
                rare_birds.append(name)

        if rare_birds:
            desc = f"Notable bird species recently spotted here include: {', '.join(rare_birds[:15])}."

            data_dict = {
                "name": f"{city_id.capitalize()} Birding Hotspot",
                "slug": f"{city_id}-birding-hotspot",
                "kind": "wildlife",
                "city_id": city_id,
                "description": desc,
                "geo_lat": self.HOTSPOTS.get(city_id, (lat, 0))[0],
                "geo_lon": self.HOTSPOTS.get(city_id, (0, 0))[1],
                "source_tier": self.tier,
                "fetched_at": raw.fetched_at,
                "source_url": "https://ebird.org"
            }
            records.append(NormalizedRecord(table_name="attractions", data=data_dict))

        return records

source = EBirdSource()

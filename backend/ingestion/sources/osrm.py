import itertools
import json
from datetime import datetime, timezone
from typing import Any, Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord


class OSRMSource:
    name = "osrm"
    tier = 1
    domains = ["road_matrix"]

    CITIES = {
        "jaipur": (26.9124, 75.7873),
        "udaipur": (24.5854, 73.7125),
        "jodhpur": (26.2389, 73.0243),
        "jaisalmer": (26.9157, 70.9083),
        "pushkar": (26.4881, 74.5513),
        "bundi": (25.4398, 75.6385),
        "ranthambore": (26.0173, 76.5026),
        "mandawa": (28.0531, 75.1481)
    }

    def discover(self) -> Iterable[FetchTask]:
        city_ids = list(self.CITIES.keys())
        for orig, dest in itertools.combinations(city_ids, 2):
            lat1, lon1 = self.CITIES[orig]
            lat2, lon2 = self.CITIES[dest]
            url = f"http://router.project-osrm.org/route/v1/driving/{lon1},{lat1};{lon2},{lat2}?overview=false"
            yield FetchTask(
                url=url,
                metadata={"origin_city_id": orig, "destination_city_id": dest},
                check_robots=False
            )

    async def fetch(self, task: FetchTask, client: Any) -> RawRecord:
        resp = await client.get(task.url, check_robots=task.check_robots)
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

        data = json.loads(raw.body)
        if data.get("code") != "Ok":
            return []

        url = raw.url
        parts = url.split('/')[-1].split('?')[0].split(';')
        lon1, lat1 = map(float, parts[0].split(','))
        lon2, lat2 = map(float, parts[1].split(','))

        orig, dest = None, None
        for cid, (clat, clon) in self.CITIES.items():
            if abs(clat - lat1) < 0.01 and abs(clon - lon1) < 0.01:
                orig = cid
            if abs(clat - lat2) < 0.01 and abs(clon - lon2) < 0.01:
                dest = cid

        if not orig or not dest:
            return []

        route = data["routes"][0]
        duration_s = route["duration"]
        hours = duration_s / 3600.0

        rec1 = NormalizedRecord(
            table_name="road_matrix",
            data={
                "origin_city_id": orig,
                "destination_city_id": dest,
                "road_hours": round(hours, 2),
                "road_quality": "unknown",
                "scenic_rating": 3.0
            }
        )
        rec2 = NormalizedRecord(
            table_name="road_matrix",
            data={
                "origin_city_id": dest,
                "destination_city_id": orig,
                "road_hours": round(hours, 2),
                "road_quality": "unknown",
                "scenic_rating": 3.0
            }
        )
        return [rec1, rec2]

source = OSRMSource()

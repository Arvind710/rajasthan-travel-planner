import json
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord


class OpenMeteoSource:
    name = "open_meteo"
    tier = 1
    domains = ["climate_monthly"]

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
        start_date = "2019-01-01"
        end_date = "2023-12-31"
        for city_id, (lat, lon) in self.CITIES.items():
            url = f"https://archive-api.open-meteo.com/v1/archive?latitude={lat}&longitude={lon}&start_date={start_date}&end_date={end_date}&daily=temperature_2m_max,temperature_2m_min,precipitation_sum&timezone=Asia%2FKolkata"
            yield FetchTask(url=url, metadata={"city_id": city_id}, check_robots=False)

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
        data = json.loads(raw.body)
        if "daily" not in data:
            return []

        lat = data.get("latitude")
        lon = data.get("longitude")

        city_id = None
        min_dist = 999
        for cid, (clat, clon) in self.CITIES.items():
            dist = abs(lat - clat) + abs(lon - clon)
            if dist < min_dist:
                min_dist = dist
                city_id = cid

        daily = data["daily"]
        times = daily["time"]
        t_max = daily["temperature_2m_max"]
        t_min = daily["temperature_2m_min"]
        precip = daily["precipitation_sum"]

        month_data = defaultdict(lambda: {"t_max": [], "t_min": [], "precip": []})

        for i, t in enumerate(times):
            dt = datetime.strptime(t, "%Y-%m-%d")
            m = dt.month
            if t_max[i] is not None:
                month_data[m]["t_max"].append(t_max[i])
            if t_min[i] is not None:
                month_data[m]["t_min"].append(t_min[i])
            if precip[i] is not None:
                month_data[m]["precip"].append(precip[i])

        records = []
        for m in range(1, 13):
            if not month_data[m]["t_max"]:
                continue
            avg_t_max = sum(month_data[m]["t_max"]) / len(month_data[m]["t_max"])
            avg_t_min = sum(month_data[m]["t_min"]) / len(month_data[m]["t_min"])
            total_precip = sum(month_data[m]["precip"])
            avg_precip = total_precip / 5.0

            records.append(NormalizedRecord(
                table_name="climate_monthly",
                data={
                    "city_id": city_id,
                    "month": m,
                    "temp_min": round(avg_t_min, 1),
                    "temp_max": round(avg_t_max, 1),
                    "rain_mm": round(avg_precip, 1),
                    "source_url": raw.url,
                    "source_tier": self.tier,
                    "fetched_at": raw.fetched_at
                }
            ))

        return records

source = OpenMeteoSource()

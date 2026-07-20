from datetime import date, datetime, timezone
from typing import Any, Iterable

from astral import LocationInfo
from astral.sun import sun

from ..core.source import FetchTask, NormalizedRecord, RawRecord


class AstralSunSource:
    name = "astral_sun"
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
        yield FetchTask(url="local://astral")

    async def fetch(self, task: FetchTask, client: Any) -> RawRecord:
        import json
        return RawRecord(
            source_name=self.name,
            url=task.url,
            fetched_at=datetime.now(timezone.utc),
            status_code=200,
            headers={},
            body=json.dumps({"info": "Computed via astral library locally"})
        )

    def parse(self, raw: RawRecord) -> list[NormalizedRecord]:
        records = []
        for city_id, (lat, lon) in self.CITIES.items():
            loc = LocationInfo(city_id, "India", "Asia/Kolkata", lat, lon)
            for month in range(1, 13):
                d = date(2026, month, 15)
                s = sun(loc.observer, date=d, tzinfo=loc.timezone)
                sunrise_str = s["sunrise"].strftime("%H:%M")
                sunset_str = s["sunset"].strftime("%H:%M")

                records.append(NormalizedRecord(
                    table_name="climate_monthly",
                    data={
                        "city_id": city_id,
                        "month": month,
                        "sunrise_time": sunrise_str,
                        "sunset_time": sunset_str
                    }
                ))
        return records

source = AstralSunSource()

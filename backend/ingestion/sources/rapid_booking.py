import json
import os
from datetime import datetime, timezone
from typing import Any, Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord


class RapidBookingSource:
    name = "rapid_booking"
    tier = 3
    domains = ["stays"]

    CITIES = ["Jaipur", "Udaipur", "Jodhpur", "Jaisalmer", "Pushkar"]

    def discover(self) -> Iterable[FetchTask]:
        for city in self.CITIES:
            url = f"https://booking-com15.p.rapidapi.com/api/v1/hotels/searchDestination?query={city}"
            yield FetchTask(
                url=url,
                metadata={"city_name": city},
                check_robots=False
            )

    async def fetch(self, task: FetchTask, client: Any) -> RawRecord:
        api_key = os.environ.get("RAPIDAPI_KEY")
        if not api_key:
            return RawRecord(self.name, task.url, datetime.now(timezone.utc), 401, {}, "")

        headers = {
            "x-rapidapi-host": "booking-com15.p.rapidapi.com",
            "x-rapidapi-key": api_key
        }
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
        city_name = ""
        for city in self.CITIES:
            if city in raw.url:
                city_name = city
                break

        city_id = city_name.lower()

        data_list = data.get("data", [])
        if isinstance(data_list, list):
            for item in data_list:
                if item.get("search_type") == "city":
                    dest_id = item.get("dest_id")

                    records.append(NormalizedRecord(
                        table_name="attractions", # Testing dest extraction
                        data={
                            "name": f"{city_name} (Booking.com Dest ID: {dest_id})",
                            "slug": f"{city_id}-booking-dest-{dest_id}",
                            "kind": "other",
                            "city_id": city_id,
                            "description": f"Booking.com destination ID for {city_name} is {dest_id}.",
                            "source_tier": self.tier,
                            "fetched_at": raw.fetched_at,
                            "source_url": "https://booking.com"
                        }
                    ))
                    break # Just grab the primary city match

        return records

source = RapidBookingSource()

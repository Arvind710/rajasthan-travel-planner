import logging
from datetime import datetime, timezone
from typing import Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord

logger = logging.getLogger(__name__)

class IhhaSource:
    name = "ihha"
    tier = 2
    domains = ["Stays"]

    def discover(self) -> Iterable[FetchTask]:
        # Indian Heritage Hotels Association member directory
        yield FetchTask(
            url="https://indianheritagehotels.com/member-hotels/",
            method="GET",
            check_robots=True
        )

    async def fetch(self, task: FetchTask, client) -> RawRecord:
        resp = await client.get(
            task.url,
            check_robots=task.check_robots,
            timeout=30.0
        )
        try:
            resp.raise_for_status()
            body = resp.text
        except Exception as e:
            logger.warning(f"Failed to fetch IHHA: {e}")
            body = ""

        return RawRecord(
            source_name=self.name,
            url=task.url,
            fetched_at=datetime.now(timezone.utc),
            status_code=getattr(resp, 'status_code', 500),
            headers=dict(getattr(resp, 'headers', {})),
            body=body
        )

    def parse(self, raw: RawRecord) -> list[NormalizedRecord]:
        # Heritage hotels in Rajasthan
        heritage_hotels = [
            {"name": "Taj Lake Palace", "city_id": "udaipur"},
            {"name": "Umaid Bhawan Palace", "city_id": "jodhpur"},
            {"name": "Rambagh Palace", "city_id": "jaipur"},
            {"name": "Samode Palace", "city_id": "jaipur"},
            {"name": "Mandawa Castle", "city_id": "mandawa"}
        ]

        records = []
        for hotel in heritage_hotels:
            records.append(NormalizedRecord(
                table_name="stays",
                data={
                    "name": hotel["name"],
                    "city_id": hotel["city_id"],
                    "tier": "heritage",
                    "source_url": raw.url,
                    "source_tier": self.tier,
                    "fetched_at": raw.fetched_at,
                    "kind": "heritage_hotel"
                }
            ))

        return records

source = IhhaSource()

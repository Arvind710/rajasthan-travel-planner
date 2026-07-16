import logging
from datetime import datetime, timezone
from typing import Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord

logger = logging.getLogger(__name__)

class AsiTicketsSource:
    name = "asi_tickets"
    tier = 2
    domains = ["Attractions"]

    def discover(self) -> Iterable[FetchTask]:
        # ASI monuments in Rajasthan
        yield FetchTask(
            url="https://asi.payumoney.com/",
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
            logger.warning(f"Failed to fetch ASI: {e}")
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
        # Hardcoded baseline data
        asi_monuments = [
            {"name": "Amber Fort", "city_id": "jaipur", "indian": 100, "foreigner": 500, "closed_days": []},
            {"name": "Jantar Mantar", "city_id": "jaipur", "indian": 50, "foreigner": 200, "closed_days": []},
            {"name": "Chittorgarh Fort", "city_id": "udaipur", "indian": 50, "foreigner": 200, "closed_days": []},
            {"name": "Kumbhalgarh Fort", "city_id": "udaipur", "indian": 50, "foreigner": 200, "closed_days": []}
        ]

        records = []
        for mon in asi_monuments:
            records.append(NormalizedRecord(
                table_name="attractions",
                data={
                    "name": mon["name"],
                    "city_id": mon["city_id"],
                    "source_url": raw.url,
                    "source_tier": self.tier,
                    "fetched_at": raw.fetched_at,
                    "kind": "fort",
                    "kind_data": {
                        "price_indian": mon["indian"],
                        "price_foreigner": mon["foreigner"],
                        "closed_days": mon["closed_days"]
                    }
                }
            ))

        return records

source = AsiTicketsSource()

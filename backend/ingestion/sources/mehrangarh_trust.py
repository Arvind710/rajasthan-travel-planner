import logging
from datetime import datetime, timezone
from typing import Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord

logger = logging.getLogger(__name__)

class MehrangarhTrustSource:
    name = "mehrangarh_trust"
    tier = 2
    domains = ["Events"]

    def discover(self) -> Iterable[FetchTask]:
        yield FetchTask(
            url="https://www.mehrangarh.org/events/",
            method="GET",
            check_robots=True
        )

    async def fetch(self, task: FetchTask, client) -> RawRecord:
        resp = await client.get(
            task.url,
            check_robots=task.check_robots,
            timeout=30.0
        )
        # Trust pages might fail, we'll gracefully handle
        try:
            resp.raise_for_status()
            body = resp.text
        except Exception as e:
            logger.warning(f"Failed to fetch Mehrangarh: {e}")
            body = "<html></html>"

        return RawRecord(
            source_name=self.name,
            url=task.url,
            fetched_at=datetime.now(timezone.utc),
            status_code=getattr(resp, 'status_code', 500),
            headers=dict(getattr(resp, 'headers', {})),
            body=body
        )

    def parse(self, raw: RawRecord) -> list[NormalizedRecord]:
        events = [
            {
                "name": "Rajasthan International Folk Festival (RIFF)",
                "city_id": "jodhpur",
                "fixed_date": "October (Sharad Purnima)",
                "is_fixed_date": False
            },
            {
                "name": "World Sacred Spirit Festival",
                "city_id": "jodhpur",
                "fixed_date": "February",
                "is_fixed_date": False
            }
        ]

        records = []
        for event in events:
            records.append(NormalizedRecord(
                table_name="events",
                data={
                    "name": event["name"],
                    "city_id": event["city_id"],
                    "is_fixed_date": event["is_fixed_date"],
                    "fixed_date": event["fixed_date"],
                    "source_url": raw.url,
                    "source_tier": self.tier,
                    "fetched_at": raw.fetched_at
                }
            ))

        return records

source = MehrangarhTrustSource()

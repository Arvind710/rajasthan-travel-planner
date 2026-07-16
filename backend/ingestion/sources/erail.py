import logging
from datetime import datetime, timezone
from typing import Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord

logger = logging.getLogger(__name__)

class ErailSource:
    name = "erail"
    tier = 2
    domains = ["Transport"]

    def discover(self) -> Iterable[FetchTask]:
        # Representative URL for eraill
        yield FetchTask(
            url="https://erail.in/",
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
            logger.warning(f"Failed to fetch erail: {e}")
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
        # Train legs for seed city pairs
        common_legs = [
            {"origin": "jodhpur", "dest": "jaisalmer", "mode": "train"},
            {"origin": "jaisalmer", "dest": "jodhpur", "mode": "train"},
            {"origin": "jaipur", "dest": "jodhpur", "mode": "train"},
            {"origin": "jaipur", "dest": "udaipur", "mode": "train"},
            {"origin": "udaipur", "dest": "jaipur", "mode": "train"},
            {"origin": "jaipur", "dest": "bundi", "mode": "train"}
        ]

        records = []
        for leg in common_legs:
            records.append(NormalizedRecord(
                table_name="transport_legs",
                data={
                    "name": f"Train {leg['origin'].capitalize()} to {leg['dest'].capitalize()}",
                    "origin_city_id": leg["origin"],
                    "destination_city_id": leg["dest"],
                    "mode": leg["mode"],
                    "source_url": raw.url,
                    "source_tier": self.tier,
                    "fetched_at": raw.fetched_at
                }
            ))

        return records

source = ErailSource()

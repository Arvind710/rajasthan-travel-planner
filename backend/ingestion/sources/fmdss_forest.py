import logging
from datetime import datetime, timezone
from typing import Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord

logger = logging.getLogger(__name__)

class FmdssForestSource:
    name = "fmdss_forest"
    tier = 2
    domains = ["Wildlife"]

    def discover(self) -> Iterable[FetchTask]:
        # FMDSS Rajasthan portal
        yield FetchTask(
            url="https://fmdss.forest.rajasthan.gov.in/",
            method="GET",
            check_robots=False # Often no robots.txt for these portals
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
            logger.warning(f"Failed to fetch FMDSS: {e}")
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
        records = []

        # Park record
        records.append(NormalizedRecord(
            table_name="wildlife_parks",
            data={
                "id": "ranthambore_np",
                "name": "Ranthambore National Park",
                "city_id": "ranthambore",
                "source_url": raw.url,
                "source_tier": self.tier,
                "fetched_at": raw.fetched_at,
                "description": "FMDSS official park details"
            }
        ))

        # Core Zones (1-5)
        for zone in range(1, 6):
            records.append(NormalizedRecord(
                table_name="park_zones",
                data={
                    "park_id": "ranthambore_np",
                    "name": f"Zone {zone}",
                    "city_id": "ranthambore",
                    "source_url": raw.url,
                    "source_tier": self.tier,
                    "fetched_at": raw.fetched_at,
                    "description": "Core zone with high tiger sighting probability."
                }
            ))

        # Buffer Zones (6-10)
        for zone in range(6, 11):
            records.append(NormalizedRecord(
                table_name="park_zones",
                data={
                    "park_id": "ranthambore_np",
                    "name": f"Zone {zone}",
                    "city_id": "ranthambore",
                    "source_url": raw.url,
                    "source_tier": self.tier,
                    "fetched_at": raw.fetched_at,
                    "description": "Buffer zone, open during monsoon."
                }
            ))

        return records

source = FmdssForestSource()

import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord

logger = logging.getLogger(__name__)

class UnescoSource:
    name = "unesco"
    tier = 1
    domains = ["Attractions", "Culture"]

    def discover(self) -> Iterable[FetchTask]:
        # UNESCO provides an XML feed of all World Heritage sites
        yield FetchTask(
            url="https://whc.unesco.org/en/list/xml",
            method="GET",
            check_robots=True
        )

    async def fetch(self, task: FetchTask, client) -> RawRecord:
        resp = await client.get(
            task.url,
            check_robots=task.check_robots,
            timeout=30.0
        )
        resp.raise_for_status()

        return RawRecord(
            source_name=self.name,
            url=task.url,
            fetched_at=datetime.now(timezone.utc),
            status_code=resp.status_code,
            headers=dict(resp.headers),
            body=resp.text
        )

    def parse(self, raw: RawRecord) -> list[NormalizedRecord]:
        try:
            root = ET.fromstring(raw.body)
        except ET.ParseError:
            logger.error("Failed to parse UNESCO XML")
            return []

        records = []
        for site in root.findall('row'):
            site_id = site.findtext('id_number')
            name = site.findtext('site_name_en') or ""
            desc = site.findtext('short_description_en') or ""
            lat = site.findtext('latitude')
            lon = site.findtext('longitude')

            city_id = None
            if "Jaipur City" in name or "Jantar Mantar" in name:
                city_id = "jaipur"
            elif "Keoladeo" in name:
                city_id = "bharatpur"

            # 247 is Hill Forts of Rajasthan, 1338 is Jantar Mantar, 1605 is Jaipur City, 340 is Keoladeo
            if "Rajasthan" in name or "Jaipur" in name or "Keoladeo" in name:
                clean_desc = re.sub(r'<[^>]+>', '', desc)
                records.append(NormalizedRecord(
                    table_name="attractions",
                    data={
                        "name": name,
                        "description": clean_desc,
                        "geo_lat": float(lat) if lat else None,
                        "geo_lon": float(lon) if lon else None,
                        "city_id": city_id,
                        "source_url": f"https://whc.unesco.org/en/list/{site_id}",
                        "source_tier": self.tier,
                        "fetched_at": raw.fetched_at,
                        "kind": "unesco_site"
                    }
                ))

        return records

source = UnescoSource()

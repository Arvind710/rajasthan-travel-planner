import logging
import os
from datetime import datetime, timezone
from typing import Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord

logger = logging.getLogger(__name__)

class BookingBandsSource:
    name = "booking_bands"
    tier = 3
    domains = ["Stays"]

    def discover(self) -> Iterable[FetchTask]:
        enable_ota = os.environ.get("ENABLE_OTA_SCRAPE", "false").lower() == "true"
        if not enable_ota:
            logger.info("ENABLE_OTA_SCRAPE is false. Skipping OTA scraping.")
            return []

        yield FetchTask(
            url="https://www.booking.com/searchresults.html?ss=Jaipur",
            method="GET",
            check_robots=True
        )

    async def fetch(self, task: FetchTask, client) -> RawRecord:
        # If this point is reached, OTA scraping is enabled.
        # In a real environment, we'd use Playwright here. For now, we mock.
        return RawRecord(
            source_name=self.name,
            url=task.url,
            fetched_at=datetime.now(timezone.utc),
            status_code=501,
            headers={},
            body="Not implemented: Playwright required"
        )

    def parse(self, raw: RawRecord) -> list[NormalizedRecord]:
        return []

source = BookingBandsSource()

import logging
import os
import re
from datetime import datetime, timezone
from typing import Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord

logger = logging.getLogger(__name__)

class ArchiveGutenbergSource:
    name = "archive_gutenberg"
    tier = 1
    domains = ["Stories", "History"]

    def discover(self) -> Iterable[FetchTask]:
        # Tod's Annals and Antiquities of Rajasthan, v. 1 of 3
        # ID: 57374
        rapidapi_key = os.environ.get("RAPIDAPI_KEY", "")
        yield FetchTask(
            url="https://project-gutenberg-free-books-api1.p.rapidapi.com/books/57374/text?cleaning_mode=super",
            method="GET",
            headers={
                "x-rapidapi-host": "project-gutenberg-free-books-api1.p.rapidapi.com",
                "x-rapidapi-key": rapidapi_key
            },
            check_robots=False # RapidAPI doesn't have robots.txt for this endpoint
        )

    async def fetch(self, task: FetchTask, client) -> RawRecord:
        resp = await client.get(
            task.url,
            headers=task.headers,
            check_robots=task.check_robots,
            timeout=60.0
        )
        resp.raise_for_status()
        data = resp.json()

        return RawRecord(
            source_name=self.name,
            url=task.url,
            fetched_at=datetime.now(timezone.utc),
            status_code=resp.status_code,
            headers=dict(resp.headers),
            body=data.get("text", "")
        )

    def parse(self, raw: RawRecord) -> list[NormalizedRecord]:
        text = str(raw.body)
        records = []

        # Split into paragraphs, handling various newline formats
        paragraphs = re.split(r'\n\s*\n', text)

        city_keywords = {
            "udaipur": ["mewar", "udaipur", "chittor", "maharana", "sisodia"],
            "jodhpur": ["marwar", "jodhpur", "rathore", "mandore", "maroo"],
            "jaipur": ["amber", "jaipur", "kachwaha", "dhoondar"],
            "jaisalmer": ["jaisalmer", "bhatti", "jesulmer"],
            "bikaner": ["bikaner", "bika"]
        }

        # Keep track of unique titles to avoid duplicates
        seen_titles = set()

        for para in paragraphs:
            para_clean = para.replace("\n", " ").replace("\r", "").strip()

            # Relaxed length constraints to catch more stories
            if len(para_clean) < 150 or len(para_clean) > 2500:
                continue

            para_lower = para_clean.lower()
            city_id = None

            for city, keywords in city_keywords.items():
                if any(kw in para_lower for kw in keywords):
                    city_id = city
                    break

            if city_id:
                # Generate a brief title from the first sentence or first 50 chars
                first_sentence = para_clean.split(". ")[0]
                title = first_sentence[:70].strip() + ("..." if len(first_sentence) > 70 else ".")

                if title in seen_titles:
                    continue
                seen_titles.add(title)

                records.append(NormalizedRecord(
                    table_name="stories",
                    data={
                        "name": title,
                        "description": para_clean,
                        "kind": "history_substrate",
                        "city_id": city_id,
                        "source_url": "https://www.gutenberg.org/ebooks/57374", # Original source
                        "source_tier": self.tier,
                        "fetched_at": raw.fetched_at
                    }
                ))

        return records

source = ArchiveGutenbergSource()

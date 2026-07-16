import json
import logging
from datetime import datetime, timezone
from typing import Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord

logger = logging.getLogger(__name__)

class RedditSource:
    name = "reddit"
    tier = 1
    domains = ["Practical Intel", "Scam Patterns"]

    def discover(self) -> Iterable[FetchTask]:
        subreddits = ["solotravel", "IncredibleIndia", "india", "travel"]
        queries = ["rajasthan scam", "jaipur scam", "udaipur scam", "jodhpur scam"]

        for sub in subreddits:
            for query in queries:
                url = f"https://www.reddit.com/r/{sub}/search.json?q={query.replace(' ', '%20')}&restrict_sr=1&sort=top"
                yield FetchTask(
                    url=url,
                    method="GET",
                    headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"},
                    check_robots=False # Reddit JSON API is public but often rate limits bots.
                )

    async def fetch(self, task: FetchTask, client) -> RawRecord:
        resp = await client.get(
            task.url,
            headers=task.headers,
            check_robots=task.check_robots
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
            data = json.loads(raw.body)
        except json.JSONDecodeError:
            logger.error(f"Failed to decode Reddit JSON from {raw.url}")
            return []

        records = []
        children = data.get("data", {}).get("children", [])

        for child in children:
            post = child.get("data", {})
            title = post.get("title", "")
            selftext = post.get("selftext", "")
            url = post.get("url", "")

            # Basic deterministic extraction for now to populate scam_patterns.
            # Ideally this is enriched offline by LLMs.
            text = f"{title} {selftext}".lower()
            if "scam" in text or "fake" in text or "trap" in text or "tout" in text:
                city_id = None
                for city in ["jaipur", "udaipur", "pushkar", "jodhpur", "jaisalmer", "bundi", "ranthambore", "mandawa"]:
                    if city in text:
                        city_id = city
                        break

                records.append(NormalizedRecord(
                    table_name="scam_patterns",
                    data={
                        "name": title[:200],
                        "description": selftext[:1000],
                        "city_id": city_id,
                        "source_url": url,
                        "fetched_at": raw.fetched_at,
                        "source_tier": self.tier
                    }
                ))

        return records

source = RedditSource()

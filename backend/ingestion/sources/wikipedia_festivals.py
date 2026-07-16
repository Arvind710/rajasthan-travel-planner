import logging
from datetime import datetime, timezone
from typing import Iterable

from bs4 import BeautifulSoup

from ..core.source import FetchTask, NormalizedRecord, RawRecord

logger = logging.getLogger(__name__)

class WikipediaFestivalsSource:
    name = "wikipedia_festivals"
    tier = 2
    domains = ["Events"]

    def discover(self) -> Iterable[FetchTask]:
        # Wikipedia API for Fairs and festivals of Rajasthan
        url = "https://en.wikipedia.org/w/api.php?action=parse&page=Fairs_and_festivals_of_Rajasthan&prop=text&format=json"
        yield FetchTask(
            url=url,
            method="GET",
            check_robots=False # Wikipedia API is meant to be queried
        )

    async def fetch(self, task: FetchTask, client) -> RawRecord:
        resp = await client.get(
            task.url,
            check_robots=task.check_robots,
            timeout=30.0,
            headers={"User-Agent": "RajasthanPlanner/1.0"}
        )
        try:
            resp.raise_for_status()
            data = resp.json()
            html = data["parse"]["text"]["*"]
        except Exception as e:
            logger.warning(f"Failed to fetch Wikipedia festivals: {e}")
            html = ""

        return RawRecord(
            source_name=self.name,
            url="https://en.wikipedia.org/wiki/Fairs_and_festivals_of_Rajasthan",
            fetched_at=datetime.now(timezone.utc),
            status_code=getattr(resp, 'status_code', 500),
            headers=dict(getattr(resp, 'headers', {})),
            body=html
        )

    def parse(self, raw: RawRecord) -> list[NormalizedRecord]:
        soup = BeautifulSoup(raw.body, "html.parser")
        records = []

        for h3 in soup.find_all("h3"):
            title = h3.text.strip().replace("[edit]", "")

            # The next paragraphs usually contain the description and dates
            description = ""
            current = h3.parent.find_next_sibling()
            while current:
                if current.name == "div" and current.get("class") and any("heading" in c for c in current.get("class")):
                    break
                if current.name == "p":
                    description += current.text.strip() + " "
                current = current.find_next_sibling()

            city_id = ""
            if "Ajmer" in title:
                city_id = "ajmer"
            elif "Jaipur" in title:
                city_id = "jaipur"
            elif "Jodhpur" in title:
                city_id = "jodhpur"
            elif "Bikaner" in title:
                city_id = "bikaner"
            elif "Jaisalmer" in title:
                city_id = "jaisalmer"
            elif "Udaipur" in title:
                city_id = "udaipur"
            elif "Pushkar" in title:
                city_id = "pushkar"

            if len(description) > 20:
                records.append(NormalizedRecord(
                    table_name="events",
                    data={
                        "name": title,
                        "city_id": city_id or None,
                        "description": description.strip(),
                        "is_fixed_date": False,
                        "fixed_date": None,
                        "source_url": f"{raw.url}#{title.replace(' ', '_')}",
                        "source_tier": self.tier,
                        "fetched_at": raw.fetched_at
                    }
                ))

        return records

source = WikipediaFestivalsSource()

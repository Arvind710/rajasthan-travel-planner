import logging
from datetime import datetime, timezone
from typing import Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord

logger = logging.getLogger(__name__)

class RTDCSource:
    name = "rtdc"
    tier = 2
    domains = ["Experiences", "Events", "Stays", "Attractions", "Viewpoints", "Wildlife_Parks"]

    def discover(self) -> Iterable[FetchTask]:
        # Existing categories
        urls = [
            "https://www.tourism.rajasthan.gov.in/content/rajasthan-tourism/en/experience/fairs-and-festivals.html",
            "https://www.tourism.rajasthan.gov.in/content/rajasthan-tourism/en/experience/adventure.html",
            "https://www.tourism.rajasthan.gov.in/content/rajasthan-tourism/en/experience/heritage-properties.html"
        ]

        # All 33 traditional districts
        districts = [
            "ajmer", "alwar", "banswara", "baran", "barmer", "bharatpur",
            "bhilwara", "bikaner", "bundi", "chittorgarh", "churu", "dausa",
            "dholpur", "dungarpur", "hanumangarh", "jaipur", "jaisalmer",
            "jalore", "jhalawar", "jhunjhunu", "jodhpur", "karauli", "kota",
            "nagaur", "pali", "pratapgarh", "rajsamand", "sawai-madhopur",
            "sikar", "sirohi", "sri-ganganagar", "tonk", "udaipur",
            "kumbhalgarh-fort", "shekhawati" # Special destination pages
        ]

        for d in districts:
            urls.append(f"https://www.tourism.rajasthan.gov.in/content/rajasthan-tourism/en/tourist-destinations/{d}.html")

        for url in urls:
            yield FetchTask(
                url=url,
                method="GET",
                check_robots=True
            )

    async def fetch(self, task: FetchTask, client) -> RawRecord:
        resp = await client.get(
            task.url,
            check_robots=task.check_robots,
            timeout=30.0,
            follow_redirects=True
        )
        try:
            resp.raise_for_status()
            body = resp.text
        except Exception as e:
            logger.warning(f"Failed to fetch RTDC {task.url}: {e}")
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
        from bs4 import BeautifulSoup

        from ..core.interstitial import check_not_interstitial

        soup = BeautifulSoup(raw.body, "html.parser")
        records = []

        # 1. Parse Destinations Pages
        if "/tourist-destinations/" in raw.url:
            # Extract city from URL
            city_slug = raw.url.split("/")[-1].replace(".html", "").lower()

            # EC-E-13: every real RTDC destination page has id-bearing content
            # divs; a 200 with none of them (despite a substantial body) is a
            # bot-detection interstitial, not an empty page.
            id_divs = soup.find_all(id=True)
            check_not_interstitial(
                raw.body if isinstance(raw.body, str) else raw.body.decode("utf-8", errors="replace"),
                found_expected_marker=len(id_divs) > 0,
                source_name=self.name,
            )

            for div in id_divs:
                div_id = div['id'].lower()
                # Skip layout/technical divs
                if not div_id or "carousel" in div_id or "modal" in div_id or "navbar" in div_id or "footer" in div_id or "header" in div_id or div_id in ['page', 'content']:
                    continue

                h = div.find(['h1', 'h2', 'h3', 'h4', 'h5', 'strong'])
                if not h:
                    continue

                title = h.text.strip()
                if not title or len(title) > 100 or "Nodal Officer" in title or "Moved Permanently" in title:
                    continue

                p = div.find('p')
                description = p.text.strip() if p else ""
                if not description or len(description) < 20:
                    continue

                title_lower = title.lower()
                if any(x in title_lower for x in ["park", "safari", "sanctuary", "reserve", "biological"]):
                    table_name = "wildlife_parks"
                elif any(x in title_lower for x in ["lake", "sagar", "hill", "view", "ghat", "talab", "baori"]):
                    table_name = "viewpoints"
                else:
                    table_name = "attractions"

                data = {
                    "name": title,
                    "city_id": city_slug,
                    "description": description,
                    "source_url": f"{raw.url}#{div_id}",
                    "source_tier": self.tier,
                    "fetched_at": raw.fetched_at,
                }

                if table_name == "attractions":
                    if "temple" in title_lower or "mandir" in title_lower:
                        data["kind"] = "temple"
                    elif "fort" in title_lower or "garh" in title_lower:
                        data["kind"] = "fort"
                    elif "museum" in title_lower:
                        data["kind"] = "museum"
                    elif "mahal" in title_lower or "palace" in title_lower:
                        data["kind"] = "palace"
                    else:
                        data["kind"] = "attraction"

                records.append(NormalizedRecord(table_name=table_name, data=data))

        # 2. Parse Experience Categories
        else:
            if "fairs-and-festivals" in raw.url:
                table_name = "events"
            elif "heritage-properties" in raw.url:
                table_name = "stays"
            else:
                table_name = "experiences"

            for heading in soup.find_all(['h2', 'h3']):
                title = heading.text.strip()
                if not title or "Nodal Officer" in title or "Subscription Form" in title or "Moved Permanently" in title:
                    continue

                p = heading.find_next('p')
                description = p.text.strip() if p else f"Rajasthan Tourism: {title}"

                data = {
                    "name": title,
                    "city_id": "jaipur", # Fallback
                    "source_url": raw.url,
                    "source_tier": self.tier,
                    "fetched_at": raw.fetched_at,
                }

                if table_name == "events":
                    data["description"] = description
                elif table_name == "experiences":
                    data["description"] = description
                    data["duration_hours"] = 2
                    data["is_bookable"] = False
                elif table_name == "stays":
                    data["price_band"] = "luxury"
                    data["tier"] = "heritage"
                    data["kind"] = "heritage_property"

                records.append(NormalizedRecord(table_name=table_name, data=data))

        return records

source = RTDCSource()

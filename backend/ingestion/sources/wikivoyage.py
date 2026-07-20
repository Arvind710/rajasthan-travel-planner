import json
from datetime import datetime, timezone
from typing import Any, Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord


class WikivoyageSource:
    name = "wikivoyage"
    tier = 2
    domains = ["attractions", "restaurants", "stays"]

    CITIES = {
        "jaipur": "Jaipur",
        "udaipur": "Udaipur",
        "jodhpur": "Jodhpur",
        "jaisalmer": "Jaisalmer",
        "pushkar": "Pushkar",
        "bundi": "Bundi",
        "ranthambore": "Ranthambore_National_Park",
        "mandawa": "Mandawa"
    }

    def discover(self) -> Iterable[FetchTask]:
        for city_id, page_title in self.CITIES.items():
            url = f"https://en.wikivoyage.org/w/api.php?action=query&prop=revisions&rvprop=content&rvslots=main&titles={page_title}&format=json"
            yield FetchTask(
                url=url,
                metadata={"city_id": city_id, "page_title": page_title},
                check_robots=False
            )

    async def fetch(self, task: FetchTask, client: Any) -> RawRecord:
        resp = await client.get(task.url, check_robots=task.check_robots)
        return RawRecord(
            source_name=self.name,
            url=task.url,
            fetched_at=datetime.now(timezone.utc),
            status_code=resp.status_code,
            headers=dict(resp.headers),
            body=resp.text
        )

    def parse(self, raw: RawRecord) -> list[NormalizedRecord]:
        if raw.status_code != 200:
            return []

        data = json.loads(raw.body)
        pages = data.get("query", {}).get("pages", {})

        city_id = "unknown"
        for k, v in self.CITIES.items():
            if v in raw.url:
                city_id = k
                break

        records = []
        for _page_id, page in pages.items():
            if "revisions" not in page:
                continue
            content = page["revisions"][0]["slots"]["main"]["*"]

            import re

            matches = re.finditer(r'\{\{(see|do|eat|sleep)\s*\|(.*?)\}\}', content, re.IGNORECASE | re.DOTALL)
            for m in matches:
                tag = m.group(1).lower()
                params_str = m.group(2)

                params = {}
                for param in params_str.split('|'):
                    if '=' in param:
                        k, v = param.split('=', 1)
                        params[k.strip().lower()] = v.strip()

                name = params.get('name', '')
                if not name:
                    continue

                import re
                slug = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')
                slug = f"{city_id}-{slug}"

                desc = params.get('content', params.get('description', ''))
                lat = params.get('lat')
                lon = params.get('long')

                table_name = "attractions"
                if tag in ['see', 'do']:
                    table_name = "attractions"
                    data_dict = {"kind": "other"}
                elif tag == 'eat':
                    table_name = "restaurants"
                    data_dict = {}
                elif tag == 'sleep':
                    table_name = "stays"
                    data_dict = {}

                data_dict.update({
                    "name": name,
                    "slug": slug,
                    "city_id": city_id,
                    "description": desc,
                    "source_tier": self.tier,
                    "fetched_at": raw.fetched_at,
                    "source_url": "https://en.wikivoyage.org/wiki/" + self.CITIES.get(city_id, "")
                })

                if lat and lon:
                    try:
                        data_dict["geo_lat"] = float(lat)
                        data_dict["geo_lon"] = float(lon)
                    except (TypeError, ValueError):
                        pass

                records.append(NormalizedRecord(table_name=table_name, data=data_dict))

        return records

source = WikivoyageSource()

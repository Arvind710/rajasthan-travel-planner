import json
import urllib.parse
from datetime import datetime, timezone
from typing import Any, Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord


class WikidataSource:
    name = "wikidata"
    tier = 1
    domains = ["cities", "attractions"]

    def discover(self) -> Iterable[FetchTask]:
        query_all = """
        SELECT ?item ?itemLabel ?typeLabel ?coord ?article WHERE {
          VALUES ?type { wd:Q515 wd:Q57831 wd:Q16560 wd:Q175147 wd:Q12518 wd:Q4022 }
          ?item wdt:P31/wdt:P279* ?type .
          ?item wdt:P131+ wd:Q1437 .
          OPTIONAL { ?item wdt:P625 ?coord . }
          OPTIONAL {
            ?article schema:about ?item ;
                     schema:isPartOf <https://en.wikipedia.org/> .
          }
          SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
        } LIMIT 200
        """
        url = "https://query.wikidata.org/sparql?query=" + urllib.parse.quote(query_all)
        headers = {"Accept": "application/sparql-results+json"}
        yield FetchTask(url=url, headers=headers, check_robots=False)

    async def fetch(self, task: FetchTask, client: Any) -> RawRecord:
        resp = await client.get(task.url, headers=task.headers, check_robots=task.check_robots)
        return RawRecord(
            source_name=self.name,
            url=task.url,
            fetched_at=datetime.now(timezone.utc),
            status_code=resp.status_code,
            headers=dict(resp.headers),
            body=resp.text
        )

    def parse(self, raw: RawRecord) -> list[NormalizedRecord]:
        data = json.loads(raw.body)
        results = data.get("results", {}).get("bindings", [])

        records = []
        for r in results:
            name = r.get("itemLabel", {}).get("value", "")
            type_lbl = r.get("typeLabel", {}).get("value", "city").lower()
            article = r.get("article", {}).get("value", "")
            coord = r.get("coord", {}).get("value", "")

            lat, lon = None, None
            if coord.startswith("Point("):
                parts = coord[6:-1].split()
                if len(parts) == 2:
                    lon, lat = float(parts[0]), float(parts[1])

            slug = name.lower().replace(" ", "-")

            if "city" in type_lbl or "town" in type_lbl or "village" in type_lbl:
                table = "cities"
                d = {
                    "id": slug,
                    "name": name,
                    "slug": slug,
                    "geo_lat": lat,
                    "geo_lon": lon,
                    "source_url": article or raw.url,
                    "source_tier": self.tier,
                    "fetched_at": raw.fetched_at
                }
            else:
                table = "attractions"
                d = {
                    "id": slug,
                    "name": name,
                    "slug": slug,
                    "geo_lat": lat,
                    "geo_lon": lon,
                    "kind": type_lbl,
                    "source_url": article or raw.url,
                    "source_tier": self.tier,
                    "fetched_at": raw.fetched_at
                }
            records.append(NormalizedRecord(table_name=table, data=d))

        return records

source = WikidataSource()

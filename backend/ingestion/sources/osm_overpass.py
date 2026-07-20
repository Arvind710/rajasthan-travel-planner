import json
import logging
from datetime import datetime, timezone
from typing import Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord

logger = logging.getLogger(__name__)

class OSMOverpassSource:
    name = "osm_overpass"
    tier = 1
    domains = ["Stays", "Restaurants", "Viewpoints"]

    def discover(self) -> Iterable[FetchTask]:
        # Cities defined in architecture
        # Cities defined in architecture
        cities = {
            "jaipur": {"name": "Jaipur", "bbox": "26.75,75.65,27.05,75.95"},
            "udaipur": {"name": "Udaipur", "bbox": "24.50,73.60,24.70,73.80"},
            "pushkar": {"name": "Pushkar", "bbox": "26.45,74.50,26.55,74.65"},
            "jodhpur": {"name": "Jodhpur", "bbox": "26.15,72.90,26.40,73.15"},
            "jaisalmer": {"name": "Jaisalmer", "bbox": "26.85,70.80,27.00,71.00"},
            "bundi": {"name": "Bundi", "bbox": "25.40,75.60,25.50,75.70"},
            "ranthambore": {"name": "Ranthambore National Park", "bbox": "25.90,76.35,26.10,76.65"},
            "mandawa": {"name": "Mandawa", "bbox": "28.00,75.10,28.10,75.20"},
            # Phase 9 §4.3: architecture-named destinations with zero KB rows
            # under any spelling (rtdc's district pages already cover
            # Bikaner/Chittorgarh/Kumbhalgarh/Ranakpur/Bharatpur/Alwar-
            # Sariska-Bhangarh/Ajmer/Jawai/Barmer/Sambhar-adjacent Tonk/Kota/
            # Abhaneri under their district city_ids -- confirmed by query
            # before adding these, not assumed). Osian/Khichan/Sambhar Lake
            # genuinely have ~zero tagged nodes in OSM even at a widened
            # catchment radius (confirmed empty twice, not a bbox mistake) --
            # documented as known KB debt in PROGRESS.md rather than
            # papering over it; Mount Abu's own bbox is real and populated.
            "mount_abu": {"name": "Mount Abu", "bbox": "24.55,72.68,24.62,72.73"},
            "osian": {"name": "Osian", "bbox": "26.68,72.88,26.80,73.00"},
            "khichan": {"name": "Khichan", "bbox": "27.15,72.55,27.30,72.70"},
            "sambhar": {"name": "Sambhar Lake", "bbox": "26.85,75.00,27.00,75.20"},
        }

        for city_id, city_info in cities.items():
            min_lat, min_lon, max_lat, max_lon = map(float, city_info['bbox'].split(','))
            mid_lat = (min_lat + max_lat) / 2.0
            mid_lon = (min_lon + max_lon) / 2.0

            quadrants = [
                f"{min_lat},{min_lon},{mid_lat},{mid_lon}", # bottom-left
                f"{min_lat},{mid_lon},{mid_lat},{max_lon}", # bottom-right
                f"{mid_lat},{min_lon},{max_lat},{mid_lon}", # top-left
                f"{mid_lat},{mid_lon},{max_lat},{max_lon}"  # top-right
            ]

            for i, bbox in enumerate(quadrants):
                query = f"""
                [out:json][timeout:180][bbox:{bbox}];
                (
                  node["tourism"="hotel"];
                  node["amenity"="restaurant"];
                  node["tourism"="viewpoint"];
                  node["tourism"="attraction"];
                  node["tourism"="museum"];
                  node["historic"];
                );
                out body;
                >;
                out skel qt;
                """

                # Phase 9: the kumi.systems mirror was consistently returning
                # 504s when this ran; the primary instance answered fine.
                url = "https://overpass-api.de/api/interpreter"
                yield FetchTask(
                    url=url,
                    method="POST",
                    data={"data": query},
                    metadata={"city_id": city_id, "quadrant": i},
                    check_robots=False # Overpass API expects direct queries
                )

    async def fetch(self, task: FetchTask, client) -> RawRecord:
        resp = await client.post(
            task.url,
            data=task.data,
            check_robots=task.check_robots,
            timeout=120.0
        )
        resp.raise_for_status()

        return RawRecord(
            source_name=self.name,
            url=f"{task.url}?city={task.metadata['city_id']}",
            fetched_at=datetime.now(timezone.utc),
            status_code=resp.status_code,
            headers=dict(resp.headers),
            body=resp.text
        )

    def parse(self, raw: RawRecord) -> list[NormalizedRecord]:
        try:
            data = json.loads(raw.body)
        except json.JSONDecodeError:
            logger.error("Failed to decode Overpass JSON response")
            return []

        city_id = raw.url.split("city=")[-1] if "city=" in raw.url else None

        records = []
        for element in data.get("elements", []):
            if element.get("type") != "node":
                continue

            tags = element.get("tags", {})
            name = tags.get("name")
            if not name:
                continue

            lat = element.get("lat")
            lon = element.get("lon")

            common_data = {
                "name": name,
                "city_id": city_id,
                "geo_lat": lat,
                "geo_lon": lon,
                "source_tier": self.tier,
                "fetched_at": raw.fetched_at,
                "source_url": f"https://www.openstreetmap.org/node/{element['id']}"
            }

            if tags.get("tourism") == "hotel":
                records.append(NormalizedRecord(
                    table_name="stays",
                    data={**common_data, "kind": "hotel"}
                ))
            elif tags.get("amenity") == "restaurant":
                records.append(NormalizedRecord(
                    table_name="restaurants",
                    data=common_data
                ))
            elif tags.get("tourism") == "viewpoint":
                records.append(NormalizedRecord(
                    table_name="viewpoints",
                    data=common_data
                ))
            elif tags.get("tourism") in ("attraction", "museum") or "historic" in tags:
                # Phase 9 §4.3: small destinations (Mount Abu, Osian, Khichan,
                # Sambhar) aren't covered by rtdc's district-page scrape, so
                # they had zero attractions-table content before this --
                # OSM's tourism=attraction/museum and historic=* tags are the
                # only free source left for them.
                records.append(NormalizedRecord(
                    table_name="attractions",
                    data={**common_data, "kind": tags.get("historic") or tags.get("tourism"), "description": tags.get("description")}
                ))

        return records

source = OSMOverpassSource()

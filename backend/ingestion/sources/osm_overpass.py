import gzip
import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from ..core.source import FetchTask, NormalizedRecord, RawRecord
from ._overpass import fetch_bbox

logger = logging.getLogger(__name__)

# The statement block, shared by every tile. `out center tags` returns coords
# for ways/relations (their centroid) as well as nodes, and drops the geometry
# recursion the old query needed -- much lighter, so far fewer timeouts.
_BODY_TEMPLATE = """
[out:json][timeout:90][bbox:{bbox}];
(
  nwr["tourism"~"^(hotel|guest_house|hostel|apartment|resort|motel|chalet)$"];
  nwr["amenity"~"^(restaurant|cafe|fast_food)$"];
  nwr["tourism"~"^(viewpoint|attraction|museum|gallery|artwork|zoo|theme_park)$"];
  nwr["historic"];
  nwr["amenity"="marketplace"];
  nwr["shop"~"^(bazaar|handicraft|art|jewelry|craft)$"];
  nwr["amenity"="place_of_worship"];
  nwr["leisure"~"^(park|garden|nature_reserve)$"];
);
out center tags;
"""

# A stable, mirror-independent URL per tile so the raw store dedupes correctly
# and a re-run resumes (only missing/failed tiles hit the network again).
_RAW_DIR = Path("data/raw/osm_overpass")


def _canonical_url(city_id: str, quadrant: int) -> str:
    return f"https://overpass-api.de/api/interpreter?city={city_id}&q={quadrant}"


def _cached_body(url: str) -> str | None:
    """Return the verbatim cached Overpass body for this canonical URL from any
    prior date, or None. Lets a re-run skip already-fetched tiles."""
    url_hash = hashlib.sha1(url.encode()).hexdigest()
    if not _RAW_DIR.exists():
        return None
    for path in sorted(_RAW_DIR.glob(f"*/{url_hash}.json.gz"), reverse=True):
        try:
            with gzip.open(path, "rt", encoding="utf-8") as f:
                return json.load(f)["body"]
        except Exception:
            continue
    return None


# Detail-capture helpers ------------------------------------------------------
# Every field written below comes verbatim from a real OSM tag on the fetched
# node/way/relation -- nothing is invented. Absent tags simply produce no key.

def _to_bool(v: str | None) -> bool | None:
    if v is None:
        return None
    v = v.strip().lower()
    if v in ("yes", "designated", "true", "1"):
        return True
    if v in ("no", "false", "0"):
        return False
    if v == "limited":
        # OSM's wheelchair=limited -- honestly not fully accessible.
        return False
    return None


def _media_from_tags(tags: dict[str, str]) -> list[str]:
    """Real image references OSM carries. Wikimedia Commons filenames are
    turned into their canonical file URL (a real, resolvable link)."""
    media: list[str] = []
    if tags.get("image"):
        media.append(tags["image"])
    commons = tags.get("wikimedia_commons")
    if commons and commons.startswith("File:"):
        media.append(f"https://commons.wikimedia.org/wiki/{commons.replace(' ', '_')}")
    if tags.get("wikipedia"):
        media.append("https://en.wikipedia.org/wiki/" + tags["wikipedia"].split(":", 1)[-1].replace(" ", "_"))
    return media


def _kind_data_from_tags(tags: dict[str, str]) -> dict[str, Any]:
    """Structured detail extracted verbatim from OSM tags. Only keys with a
    real value are emitted."""
    kd: dict[str, Any] = {}
    for src_key, dst_key in (
        ("opening_hours", "opening_hours"),
        ("website", "website"),
        ("contact:website", "website"),
        ("phone", "phone"),
        ("contact:phone", "phone"),
        ("email", "email"),
        ("operator", "operator"),
        ("fee", "fee"),
        ("religion", "religion"),
        ("denomination", "denomination"),
        ("historic", "historic_type"),
        ("heritage", "heritage"),
        ("start_date", "inception"),
    ):
        if tags.get(src_key) and dst_key not in kd:
            kd[dst_key] = tags[src_key]

    wheel = _to_bool(tags.get("wheelchair"))
    if wheel is not None:
        kd["wheelchair_accessible"] = wheel
    return kd


def _amenities_from_tags(tags: dict[str, str]) -> list[str]:
    """Amenity flags for stays -- each corresponds to a real OSM tag."""
    out: list[str] = []
    flag_tags = {
        "internet_access": lambda v: v not in ("no", "false"),
        "swimming_pool": lambda v: v not in ("no", "false"),
        "air_conditioning": lambda v: v not in ("no", "false"),
        "wheelchair": lambda v: v in ("yes", "designated"),
        "smoking": lambda v: v == "no",  # non-smoking is the amenity
    }
    labels = {
        "internet_access": "wifi",
        "swimming_pool": "pool",
        "air_conditioning": "air_conditioning",
        "wheelchair": "wheelchair_access",
        "smoking": "non_smoking",
    }
    for k, pred in flag_tags.items():
        v = tags.get(k)
        if v and pred(v):
            out.append(labels[k])
    if tags.get("stars"):
        out.append(f"{tags['stars']}_star")
    if tags.get("bar") in ("yes", "separate"):
        out.append("bar")
    if tags.get("restaurant") == "yes":
        out.append("restaurant")
    return out


class OSMOverpassSource:
    name = "osm_overpass"
    tier = 1
    domains = ["Stays", "Restaurants", "Viewpoints", "Attractions", "Markets"]

    def discover(self) -> Iterable[FetchTask]:
        # Bounding boxes are real geographic extents of each destination.
        cities = {
            "jaipur": {"name": "Jaipur", "bbox": "26.75,75.65,27.05,75.95"},
            "udaipur": {"name": "Udaipur", "bbox": "24.50,73.60,24.70,73.80"},
            "pushkar": {"name": "Pushkar", "bbox": "26.45,74.50,26.55,74.65"},
            "jodhpur": {"name": "Jodhpur", "bbox": "26.15,72.90,26.40,73.15"},
            "jaisalmer": {"name": "Jaisalmer", "bbox": "26.85,70.80,27.00,71.00"},
            "bundi": {"name": "Bundi", "bbox": "25.40,75.60,25.50,75.70"},
            "ranthambore": {"name": "Ranthambore National Park", "bbox": "25.90,76.35,26.10,76.65"},
            "mandawa": {"name": "Mandawa", "bbox": "28.00,75.10,28.10,75.20"},
            "mount_abu": {"name": "Mount Abu", "bbox": "24.55,72.68,24.62,72.73"},
            "osian": {"name": "Osian", "bbox": "26.68,72.88,26.80,73.00"},
            "khichan": {"name": "Khichan", "bbox": "27.15,72.55,27.30,72.70"},
            "sambhar": {"name": "Sambhar Lake", "bbox": "26.85,75.00,27.00,75.20"},
            # Widened coverage: district cities already referenced by rtdc
            # attractions but with no OSM-sourced stays/restaurants/detail.
            # Bboxes are the real municipal extents of each city.
            "bikaner": {"name": "Bikaner", "bbox": "27.98,73.28,28.05,73.35"},
            "chittorgarh": {"name": "Chittorgarh", "bbox": "24.85,74.60,24.92,74.66"},
            "ajmer": {"name": "Ajmer", "bbox": "26.42,74.60,26.49,74.66"},
            "alwar": {"name": "Alwar", "bbox": "27.53,76.58,27.60,76.65"},
            "kota": {"name": "Kota", "bbox": "25.15,75.81,25.24,75.90"},
            "bharatpur": {"name": "Bharatpur", "bbox": "27.19,77.46,27.24,77.51"},
            "kumbhalgarh": {"name": "Kumbhalgarh", "bbox": "25.13,73.56,25.17,73.60"},
            "ranakpur": {"name": "Ranakpur", "bbox": "25.10,73.46,25.13,73.49"},
            # District cities that had RTDC attractions but no OSM stays/
            # restaurants. Bboxes are ±0.04° around each city's real Wikipedia
            # coordinate (fetched, not invented).
            "nagaur": {"name": "Nagaur", "bbox": "27.16,73.69,27.24,73.77"},
            "barmer": {"name": "Barmer", "bbox": "25.71,71.34,25.79,71.42"},
            "karauli": {"name": "Karauli", "bbox": "26.46,76.98,26.54,77.06"},
            "jhalawar": {"name": "Jhalawar", "bbox": "24.55,76.12,24.63,76.20"},
            "bhilwara": {"name": "Bhilwara", "bbox": "25.31,74.59,25.39,74.67"},
            "banswara": {"name": "Banswara", "bbox": "23.51,74.41,23.59,74.49"},
            "dholpur": {"name": "Dholpur", "bbox": "26.66,77.86,26.74,77.94"},
            "hanumangarh": {"name": "Hanumangarh", "bbox": "29.54,74.28,29.62,74.36"},
            "rajsamand": {"name": "Rajsamand", "bbox": "25.03,73.84,25.11,73.92"},
            "tonk": {"name": "Tonk", "bbox": "26.13,75.74,26.21,75.82"},
        }

        for city_id, city_info in cities.items():
            min_lat, min_lon, max_lat, max_lon = map(float, city_info["bbox"].split(","))
            mid_lat = (min_lat + max_lat) / 2.0
            mid_lon = (min_lon + max_lon) / 2.0

            quadrants = [
                f"{min_lat},{min_lon},{mid_lat},{mid_lon}",
                f"{min_lat},{mid_lon},{mid_lat},{max_lon}",
                f"{mid_lat},{min_lon},{max_lat},{mid_lon}",
                f"{mid_lat},{mid_lon},{max_lat},{max_lon}",
            ]

            for i, bbox in enumerate(quadrants):
                # The actual network resilience (slot-awareness, mirror
                # rotation, adaptive subdivision) lives in fetch() via
                # ._overpass.fetch_bbox -- discover just enumerates tiles.
                yield FetchTask(
                    url=_canonical_url(city_id, i),
                    method="POST",
                    metadata={"city_id": city_id, "quadrant": i, "bbox": bbox},
                    check_robots=False,
                )

    async def fetch(self, task: FetchTask, client) -> RawRecord:
        assert task.metadata is not None
        canonical = task.url

        # Resume: if this tile was fetched on any prior run, reuse it verbatim
        # instead of hitting the network again.
        cached = _cached_body(canonical)
        if cached is not None:
            logger.info("overpass: tile %s served from cache", canonical)
            body = cached
        else:
            elements = await fetch_bbox(client, task.metadata["bbox"], _BODY_TEMPLATE)
            body = json.dumps({"elements": elements})

        return RawRecord(
            source_name=self.name,
            url=canonical,
            fetched_at=datetime.now(timezone.utc),
            status_code=200,
            headers={"content-type": "application/json"},
            body=body,
        )

    def parse(self, raw: RawRecord) -> list[NormalizedRecord]:
        try:
            data = json.loads(raw.body)
        except json.JSONDecodeError:
            logger.error("Failed to decode Overpass JSON response")
            return []

        city_id = raw.url.split("city=")[-1].split("&")[0] if "city=" in raw.url else None

        records = []
        for element in data.get("elements", []):
            etype = element.get("type")
            if etype not in ("node", "way", "relation"):
                continue

            tags = element.get("tags", {})
            name = tags.get("name") or tags.get("name:en")
            if not name:
                continue

            # Nodes carry lat/lon directly; ways/relations carry a `center`
            # (from `out center`).
            if etype == "node":
                lat, lon = element.get("lat"), element.get("lon")
            else:
                center = element.get("center", {})
                lat, lon = center.get("lat"), center.get("lon")

            osm_url = f"https://www.openstreetmap.org/{etype}/{element['id']}"
            kind_data = _kind_data_from_tags(tags)
            media = _media_from_tags(tags)
            description = tags.get("description")

            common = {
                "name": name,
                "city_id": city_id,
                "geo_lat": lat,
                "geo_lon": lon,
                "source_tier": self.tier,
                "fetched_at": raw.fetched_at,
                "source_url": osm_url,
            }
            if description:
                common["description"] = description
            if media:
                common["media"] = media

            tourism = tags.get("tourism")
            amenity = tags.get("amenity")
            shop = tags.get("shop")

            # Only Attraction has a `kind_data` column; Stay/Restaurant/
            # Viewpoint/Market don't, so their structured OSM detail is stored
            # in `provenance` (a JSONB column every entity has) under "osm" --
            # otherwise the loader silently drops it. The taste-tagger reads
            # both (see _kd()).
            if tourism in ("hotel", "guest_house", "hostel", "apartment", "resort", "motel", "chalet"):
                amenities = _amenities_from_tags(tags)
                stay = {**common, "amenities": amenities, "provenance": {"osm": kind_data}}
                if tags.get("stars"):
                    stay["tier"] = f"{tags['stars']}-star"
                records.append(NormalizedRecord(table_name="stays", data=stay))
            elif amenity in ("restaurant", "cafe", "fast_food"):
                # diet:vegetarian=yes / diet:jain -> a Jain-reliable signal the
                # taste-tagger later reads from provenance.osm.
                for diet_key in ("diet:vegetarian", "diet:vegan", "diet:jain"):
                    if tags.get(diet_key):
                        kind_data[diet_key.replace(":", "_")] = tags[diet_key]
                if amenity == "fast_food":
                    kind_data["street_food"] = True
                rest = {**common, "provenance": {"osm": kind_data}}
                if tags.get("cuisine"):
                    rest["cuisine"] = tags["cuisine"]
                records.append(NormalizedRecord(table_name="restaurants", data=rest))
            elif tourism == "viewpoint":
                records.append(NormalizedRecord(table_name="viewpoints", data={**common, "provenance": {"osm": kind_data}}))
            elif amenity == "marketplace" or shop in ("bazaar", "handicraft", "art", "jewelry", "craft"):
                if shop:
                    kind_data["shop_type"] = shop
                records.append(NormalizedRecord(table_name="markets", data={**common, "provenance": {"osm": kind_data}}))
            elif (
                tourism in ("attraction", "museum", "gallery", "artwork", "zoo", "theme_park")
                or "historic" in tags
                or amenity == "place_of_worship"
                or tags.get("leisure") in ("park", "garden", "nature_reserve")
            ):
                if amenity == "place_of_worship":
                    kind = "temple"
                elif tags.get("historic"):
                    kind = tags["historic"]
                elif tourism:
                    kind = tourism
                else:
                    kind = tags.get("leisure") or "attraction"
                records.append(NormalizedRecord(
                    table_name="attractions",
                    data={**common, "kind": kind, "kind_data": kind_data},
                ))

        return records


source = OSMOverpassSource()

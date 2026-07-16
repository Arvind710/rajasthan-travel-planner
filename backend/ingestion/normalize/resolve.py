import logging
import math
import re
from typing import Any

from rapidfuzz import fuzz

logger = logging.getLogger(__name__)


def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    # Returns distance in km
    R = 6371.0
    lat1_rad = math.radians(lat1)
    lon1_rad = math.radians(lon1)
    lat2_rad = math.radians(lat2)
    lon2_rad = math.radians(lon2)

    dlon = lon2_rad - lon1_rad
    dlat = lat2_rad - lat1_rad

    a = math.sin(dlat / 2)**2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon / 2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c

def normalize_name(name: str) -> str:
    # lowercase, strip "hotel/the/palace" stopwords cautiously
    name = name.lower()
    stopwords = [r'\bthe\b', r'\bhotel\b', r'\bpalace\b']
    for sw in stopwords:
        name = re.sub(sw, '', name)
    return ' '.join(name.split())

def is_match(record1: dict[str, Any], record2: dict[str, Any]) -> bool:
    if "id" in record1 and "id" in record2 and record1["id"] and record2["id"]:
        if record1["id"] == record2["id"]:
            return True

    # special case for road_matrix
    if "origin_city_id" in record1 and "destination_city_id" in record1:
        return (record1.get("origin_city_id") == record2.get("origin_city_id") and
                record1.get("destination_city_id") == record2.get("destination_city_id"))

    # special case for climate_monthly
    if "month" in record1 and "city_id" in record1 and "temp_max" in record1:
        return (record1.get("city_id") == record2.get("city_id") and
                record1.get("month") == record2.get("month"))

    if record1.get("city_id") != record2.get("city_id") or not record1.get("city_id"):
        return False

    lat1, lon1 = record1.get("geo_lat"), record1.get("geo_lon")
    lat2, lon2 = record2.get("geo_lat"), record2.get("geo_lon")

    geo_match = False
    if lat1 is not None and lon1 is not None and lat2 is not None and lon2 is not None:
        if abs(lat1 - lat2) < 0.0001 and abs(lon1 - lon2) < 0.0001:
            geo_match = True
        elif haversine_distance(lat1, lon1, lat2, lon2) <= 0.5:
            geo_match = True

    name1 = normalize_name(record1.get("name", ""))
    name2 = normalize_name(record2.get("name", ""))

    # ratio returns 0-100, we want >= 60
    name_sim = fuzz.ratio(name1, name2) >= 60.0

    return geo_match or name_sim

def merge_records(existing: dict[str, Any], new_rec: dict[str, Any]) -> dict[str, Any]:
    # Higher tier wins, ties -> newer fetched_at
    tier_exist = existing.get("source_tier") or 99
    tier_new = new_rec.get("source_tier") or 99
    name = new_rec.get("name") or existing.get("name")

    if tier_new < tier_exist:
        logger.info(
            "tier_conflict name=%r winner_tier=%s loser_tier=%s winner_url=%s loser_url=%s",
            name, tier_new, tier_exist, new_rec.get("source_url"), existing.get("source_url"),
        )
        base = new_rec.copy()
        other = existing
    elif tier_new > tier_exist:
        logger.info(
            "tier_conflict name=%r winner_tier=%s loser_tier=%s winner_url=%s loser_url=%s",
            name, tier_exist, tier_new, existing.get("source_url"), new_rec.get("source_url"),
        )
        base = existing.copy()
        other = new_rec
    else:
        # EC-E-15: same-tier conflict -- recency wins, confidence lowered
        # (two equally-trusted sources disagreeing is itself a signal).
        from datetime import datetime, timezone
        epoch = datetime.min.replace(tzinfo=timezone.utc)
        new_fetched = new_rec.get("fetched_at") or epoch
        exist_fetched = existing.get("fetched_at") or epoch
        logger.info(
            "same_tier_conflict name=%r tier=%s url_a=%s url_b=%s",
            name, tier_new, existing.get("source_url"), new_rec.get("source_url"),
        )
        if new_fetched > exist_fetched:
            base = new_rec.copy()
            other = existing
        else:
            base = existing.copy()
            other = new_rec

        winner_confidence = base.get("confidence")
        base["confidence"] = (winner_confidence if winner_confidence is not None else 1.0) * 0.8

    # merge fields that are missing in base
    for k, v in other.items():
        if k not in base or base[k] is None:
            base[k] = v

    # keep all source attributions
    prov_base = base.get("provenance", {})
    prov_other = other.get("provenance", {})

    # provenance is dict of source -> url
    new_prov = {**prov_other, **prov_base}

    fetched_new = new_rec.get("fetched_at")
    fetched_exist = existing.get("fetched_at")

    if new_rec.get("source_url"):
        new_prov[new_rec["source_url"]] = fetched_new.isoformat() if hasattr(fetched_new, 'isoformat') else str(fetched_new)

    if existing.get("source_url"):
        new_prov[existing["source_url"]] = fetched_exist.isoformat() if hasattr(fetched_exist, 'isoformat') else str(fetched_exist)

    base["provenance"] = new_prov
    return base

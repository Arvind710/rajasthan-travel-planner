"""Populate `rentals` from Google Places (far richer than OSM's ~6 points).

For each tourist city we run a couple of text searches ("car rental in X",
"bike and scooter rental in X") and store each real operator with its Google
rating/review-count (in provenance) and a maps link. Real businesses, real
source; a day-rate is left absent (Google text-search doesn't expose it) so the
Transport agent's honest estimate still applies where we have no verified rate.
"""
import asyncio
import logging
import os
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.models import City, Rental
from app.db.session import async_session_maker

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

QUERIES = [
    ("car rental", "car"),
    ("bike and scooter rental", "bike/scooter"),
    ("bicycle rental", "bicycle"),
]
# Skip the thinnest cities (no tourism footprint) to control API spend.
SKIP = {"shekhawati", "baran", "jalore", "dausa", "tonk", "hanumangarh", "dholpur", "sambhar"}


def _search(query: str, key: str) -> list[dict]:
    url = ("https://maps.googleapis.com/maps/api/place/textsearch/json?query="
           + urllib.parse.quote(query) + f"&key={key}")
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            import json
            d = json.load(r)
        return d.get("results", []) if d.get("status") in ("OK", "ZERO_RESULTS") else []
    except Exception as exc:
        logger.warning("google search failed %r: %s", query, exc)
        return []


async def main() -> None:
    key = os.environ["GOOGLE_MAPS_API_KEY"]
    now = datetime.now(timezone.utc)
    async with async_session_maker() as session:
        cities = [c for c in (await session.execute(select(City))).scalars().all() if c.id not in SKIP]

        # keep OSM rows; only clear prior Google-sourced rows for idempotency
        await session.execute(
            Rental.__table__.delete().where(Rental.source_url.like("%maps.google%"))
        )

        seen: set[tuple] = set()
        added = 0
        for c in cities:
            for query_kind, label in QUERIES:
                for res in _search(f"{query_kind} in {c.name}", key):
                    name = res.get("name")
                    if not name:
                        continue
                    dedup = (c.id, name.lower())
                    if dedup in seen:
                        continue
                    seen.add(dedup)
                    geo = res.get("geometry", {}).get("location", {})
                    rating = res.get("rating")
                    prov = {"google_place_id": res.get("place_id")}
                    if rating is not None:
                        prov["google_rating"] = rating
                        prov["google_reviews"] = res.get("user_ratings_total", 0)
                    desc = f"{label.title()} rental ({name}) in {c.name}."
                    if rating is not None:
                        desc += f" Google {rating}/5 ({res.get('user_ratings_total',0)} reviews)."
                    if res.get("formatted_address"):
                        desc += f" {res['formatted_address']}"
                    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
                    session.add(Rental(
                        name=name, slug=f"{c.id}-rental-g-{slug}"[:180], city_id=c.id,
                        geo_lat=geo.get("lat"), geo_lon=geo.get("lng"),
                        description=desc, provenance=prov, confidence=rating,
                        source_tier=3, fetched_at=now,
                        source_url="https://maps.google.com/?q=" + urllib.parse.quote(name),
                    ))
                    added += 1
            await session.commit()
            logger.info("%s done (running total %d)", c.id, added)
        logger.info("Google rentals added: %d across %d cities", added, len(cities))


if __name__ == "__main__":
    asyncio.run(main())

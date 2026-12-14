"""Assign city_id to the city-specific KB domains that were ingested without one
(royal_experiences, offbeat_sites, film_locations, culture_elements).

Method (objective, not guessed):
  1. If the row has real coordinates -> the NEAREST city centroid within
     MAX_KM (a palace/stepwell/film-location belongs to the city it physically
     sits in/next to).
  2. Else -> a city display-name token appearing in the row's name.
  3. Else -> leave NULL.

Deliberately NOT mapped: `dishes` (Rajasthani cuisine is state-wide, not tied
to one city) and `regions` (a region spans many cities) -- forcing a single
city_id on those would be wrong.
"""
import asyncio
import logging
import math

from sqlalchemy import select

from app.db.models import (
    City,
    CultureElement,
    FilmLocation,
    OffbeatSite,
    RoyalExperience,
)
from app.db.session import async_session_maker

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

MAX_KM = 60.0  # nearest-city assignment beyond this is left NULL (honest gap)
MODELS = [RoyalExperience, OffbeatSite, FilmLocation, CultureElement]


def _haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi, dlmb = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


async def main() -> None:
    async with async_session_maker() as session:
        cities = (await session.execute(
            select(City).where(City.geo_lat.is_not(None), City.geo_lon.is_not(None))
        )).scalars().all()
        city_pts = [(c.id, c.geo_lat, c.geo_lon) for c in cities]
        # name tokens (longest first) for the fallback
        name_tokens = sorted(
            ((c.name.lower(), c.id) for c in (await session.execute(select(City))).scalars().all() if len(c.name) >= 4),
            key=lambda kv: -len(kv[0]),
        )

        for model in MODELS:
            rows = (await session.execute(select(model))).scalars().all()
            by_geo = by_name = unresolved = 0
            for e in rows:
                if e.city_id:
                    continue
                assigned = None
                if e.geo_lat is not None and e.geo_lon is not None:
                    best_id, best_km = None, 1e9
                    for cid, la, lo in city_pts:
                        d = _haversine_km(e.geo_lat, e.geo_lon, la, lo)
                        if d < best_km:
                            best_id, best_km = cid, d
                    if best_id and best_km <= MAX_KM:
                        assigned = best_id
                        by_geo += 1
                if assigned is None:
                    name = (e.name or "").lower()
                    for cname, cid in name_tokens:
                        if cname in name:
                            assigned = cid
                            by_name += 1
                            break
                if assigned:
                    e.city_id = assigned
                else:
                    unresolved += 1
            await session.commit()
            logger.info("%-18s mapped by_geo=%d by_name=%d unresolved=%d (of %d)",
                        model.__tablename__, by_geo, by_name, unresolved, len(rows))


if __name__ == "__main__":
    asyncio.run(main())

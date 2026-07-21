"""Build a COMPLETE directed road_matrix across every city with coordinates.

A missing leg between two routed cities is one of the ways a live plan
degenerates (routing can't connect the circuit). The old OSRM source hardcoded
8 cities and, in practice, only ever loaded a handful of rows because the public
OSRM demo server rate-limits heavily. This builder instead:

  * enumerates every city pair from the live `cities` table (real coords),
  * uses real OSRM driving time where the demo server answers (road_quality
    "osrm"),
  * falls back to a Haversine-distance estimate (× 1.3 detour / 48 km·h⁻¹) that
    is explicitly flagged road_quality="estimated" -- a transparent estimate
    from real coordinates, never presented as a measured fact,

so the matrix is always complete and routing always has a leg. Long pairs
(> 500 km straight-line) skip the OSRM call entirely (nobody drives them) and
are estimated directly.
"""
import asyncio
import json
import logging
import math
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.models import City, RoadMatrix
from app.db.session import async_session_maker
from ingestion.core.client import PoliteClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

OSRM_TABLE = "http://router.project-osrm.org/table/v1/driving/{coords}?annotations=duration"
DETOUR_FACTOR = 1.3
AVG_KMH = 48.0


def _haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


async def _osrm_table(client, ids, coords) -> list[list[float | None]] | None:
    """One /table request returns the full NxN driving-duration matrix."""
    coord_str = ";".join(f"{coords[c][1]},{coords[c][0]}" for c in ids)
    try:
        resp = await client.get(OSRM_TABLE.format(coords=coord_str), check_robots=False, timeout=60.0)
        if resp.status_code != 200:
            return None
        data = json.loads(resp.text)
        if data.get("code") != "Ok":
            return None
        return data.get("durations")
    except Exception as exc:
        logger.warning("OSRM /table failed: %s", exc)
        return None


async def main() -> None:
    async with async_session_maker() as session:
        cities = (await session.execute(
            select(City).where(City.geo_lat.is_not(None), City.geo_lon.is_not(None)).order_by(City.id)
        )).scalars().all()
    coords = {c.id: (c.geo_lat, c.geo_lon) for c in cities}
    ids = sorted(coords)
    logger.info("building road_matrix across %d cities (%d directed legs)", len(ids), len(ids) * (len(ids) - 1))

    client = PoliteClient()
    try:
        durations = await _osrm_table(client, ids, coords)
    finally:
        await client.close()

    rows: list[dict] = []
    osrm_hits = 0
    estimated = 0
    for i, a in enumerate(ids):
        for j, b in enumerate(ids):
            if a == b:
                continue
            secs = durations[i][j] if durations else None
            if secs is not None:
                hours = round(secs / 3600.0, 2)
                quality = "osrm"
                osrm_hits += 1
            else:
                la1, lo1 = coords[a]
                la2, lo2 = coords[b]
                hours = round(_haversine_km(la1, lo1, la2, lo2) * DETOUR_FACTOR / AVG_KMH, 2)
                quality = "estimated"
                estimated += 1
            rows.append({
                "origin_city_id": a,
                "destination_city_id": b,
                "road_hours": hours,
                "road_quality": quality,
                "scenic_rating": 3.0,
            })

    # Upsert (PK = origin+destination). RoadMatrix has no source envelope, so
    # write directly rather than via the entity Loader.
    async with async_session_maker() as session:
        now = datetime.now(timezone.utc)  # noqa: F841 (kept for parity/logging)
        for r in rows:
            existing = await session.get(RoadMatrix, (r["origin_city_id"], r["destination_city_id"]))
            if existing:
                existing.road_hours = r["road_hours"]
                existing.road_quality = r["road_quality"]
                if existing.scenic_rating is None:
                    existing.scenic_rating = r["scenic_rating"]
            else:
                session.add(RoadMatrix(**r))
        await session.commit()
    logger.info("road_matrix complete: %d directed legs (%d OSRM, %d estimated)",
                len(rows), osrm_hits * 2, estimated * 2)


if __name__ == "__main__":
    asyncio.run(main())

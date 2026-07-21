"""Build 12-month climate normals for every city with coordinates.

Temperature/rain come from the Open-Meteo archive API (free, no key) averaged
over 2019-2023 -- real observed data. Sunrise/sunset are computed with `astral`
for the 15th of each month (a deterministic astronomical calculation, not a
fetched fact). Upserts explicitly by (city_id, month) so a rerun refreshes
rather than duplicating, and different months never collide (the generic entity
Loader's name/geo matching is wrong for this table).
"""
import asyncio
import json
import logging
from collections import defaultdict
from datetime import date, datetime

from astral import LocationInfo
from astral.sun import sun
from sqlalchemy import select

from app.db.models import City, ClimateMonthly
from app.db.session import async_session_maker
from ingestion.core.client import PoliteClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

ARCHIVE = (
    "https://archive-api.open-meteo.com/v1/archive?latitude={lat}&longitude={lon}"
    "&start_date=2019-01-01&end_date=2023-12-31"
    "&daily=temperature_2m_max,temperature_2m_min,precipitation_sum&timezone=Asia%2FKolkata"
)


def _sun_times(lat: float, lon: float, month: int) -> tuple[str | None, str | None]:
    try:
        loc = LocationInfo(latitude=lat, longitude=lon)
        s = sun(loc.observer, date=date(2024, month, 15), tzinfo="Asia/Kolkata")
        return s["sunrise"].strftime("%H:%M"), s["sunset"].strftime("%H:%M")
    except Exception:
        return None, None


async def _monthly_normals(client, lat, lon) -> dict[int, dict]:
    resp = await client.get(ARCHIVE.format(lat=lat, lon=lon), check_robots=False)
    if resp.status_code != 200:
        return {}
    data = json.loads(resp.text)
    daily = data.get("daily")
    if not daily:
        return {}
    agg = defaultdict(lambda: {"tmax": [], "tmin": [], "precip": []})
    for i, t in enumerate(daily["time"]):
        m = datetime.strptime(t, "%Y-%m-%d").month
        if daily["temperature_2m_max"][i] is not None:
            agg[m]["tmax"].append(daily["temperature_2m_max"][i])
        if daily["temperature_2m_min"][i] is not None:
            agg[m]["tmin"].append(daily["temperature_2m_min"][i])
        if daily["precipitation_sum"][i] is not None:
            agg[m]["precip"].append(daily["precipitation_sum"][i])
    out = {}
    for m in range(1, 13):
        if not agg[m]["tmax"]:
            continue
        out[m] = {
            "temp_max": round(sum(agg[m]["tmax"]) / len(agg[m]["tmax"]), 1),
            "temp_min": round(sum(agg[m]["tmin"]) / len(agg[m]["tmin"]), 1),
            "rain_mm": round(sum(agg[m]["precip"]) / 5.0, 1),  # avg monthly total over 5 yrs
        }
    return out


async def main() -> None:
    async with async_session_maker() as session:
        cities = (await session.execute(
            select(City).where(City.geo_lat.is_not(None), City.geo_lon.is_not(None)).order_by(City.id)
        )).scalars().all()
        coords = {c.id: (c.geo_lat, c.geo_lon) for c in cities}

    client = PoliteClient()
    per_city: dict[str, dict[int, dict]] = {}
    try:
        for cid, (lat, lon) in coords.items():
            normals = await _monthly_normals(client, lat, lon)
            if normals:
                per_city[cid] = normals
                logger.info("%s: %d months", cid, len(normals))
            else:
                logger.warning("%s: no climate data", cid)
    finally:
        await client.close()

    written = 0
    async with async_session_maker() as session:
        for cid, months in per_city.items():
            lat, lon = coords[cid]
            existing = {
                r.month: r for r in (await session.execute(
                    select(ClimateMonthly).where(ClimateMonthly.city_id == cid)
                )).scalars().all()
            }
            for m, vals in months.items():
                sunrise, sunset = _sun_times(lat, lon, m)
                row = existing.get(m)
                if row is None:
                    row = ClimateMonthly(city_id=cid, month=m)
                    session.add(row)
                row.temp_min = vals["temp_min"]
                row.temp_max = vals["temp_max"]
                row.rain_mm = vals["rain_mm"]
                row.sunrise_time = sunrise
                row.sunset_time = sunset
                written += 1
        await session.commit()
    logger.info("climate_monthly: %d city-months written across %d cities", written, len(per_city))


if __name__ == "__main__":
    asyncio.run(main())

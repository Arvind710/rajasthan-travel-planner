"""Data-access helpers for the Local Intelligence Agent (Phase 5 §4.5)."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Attraction, ClimateMonthly, ScamPattern
from app.models.kb import EntityEnvelope


async def climate_for(session: AsyncSession, city_id: str, month: int) -> dict[str, float | str | None] | None:
    """One city's climate normals for a calendar month, or None if the KB
    has no row for it (never invented -- caller must degrade gracefully)."""
    stmt = select(ClimateMonthly).where(ClimateMonthly.city_id == city_id, ClimateMonthly.month == month)
    result = await session.execute(stmt)
    row = result.scalars().first()
    if row is None:
        return None
    return {
        "temp_min": row.temp_min,
        "temp_max": row.temp_max,
        "rain_mm": row.rain_mm,
        "sunrise_time": row.sunrise_time,
        "sunset_time": row.sunset_time,
    }


async def scam_patterns_for(session: AsyncSession, city_id: str) -> list[EntityEnvelope]:
    stmt = select(ScamPattern).where(ScamPattern.city_id == city_id, ScamPattern.defunct.is_(False), ScamPattern.quarantined.is_(False)).order_by(ScamPattern.id)
    result = await session.execute(stmt)
    return [
        EntityEnvelope(
            id=p.id, name=p.name, city_id=p.city_id, description=p.description,
            source_url=p.source_url, fetched_at=p.fetched_at, confidence=p.confidence,
        )
        for p in result.scalars().all()
    ]


async def park_closures_for(session: AsyncSession, city_id: str, start: date, end: date) -> list[dict[str, object]]:
    """Wildlife-park-style seasonal closures overlapping [start, end] for one
    city. Reuses the exact `kind_data.closed_months` mechanism already
    established for attraction scheduling (app/dal/attractions.py::open_on,
    EC-C-02) -- a park closure is a kind="wildlife_park" Attraction row with
    that field set, not a separate table (see ingestion/reclassify_wildlife_parks.py
    for why genuine park rows live in `attractions`, not `wildlife_parks`)."""
    stmt = select(Attraction).where(Attraction.city_id == city_id, Attraction.kind == "wildlife_park").order_by(Attraction.id)
    result = await session.execute(stmt)
    closures: list[dict[str, object]] = []

    months_in_window: set[int] = set()
    y, m = start.year, start.month
    for _ in range(24):  # hard cap: no real trip spans 2 years
        months_in_window.add(m)
        if (y, m) >= (end.year, end.month):
            break
        m += 1
        if m > 12:
            m = 1
            y += 1

    for park in result.scalars().all():
        closed_months = (park.kind_data or {}).get("closed_months") if park.kind_data else None
        if not closed_months:
            continue
        overlap = sorted(set(closed_months) & months_in_window)
        if overlap:
            closures.append({"park_id": park.id, "park_name": park.name, "closed_months": overlap})
    return closures

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Event, EventDate
from app.models.kb import EntityEnvelope


async def overlapping_events(
    session: AsyncSession, city_id: str, start: date, end: date
) -> list[EntityEnvelope]:
    """Events in `city_id` with a resolved EventDate overlapping [start, end].
    EC-C-13 (festival collision): the routing/crowd-curve layer's hook for
    "does this window hit a major fair" -- e.g. Pushkar Camel Fair. Events
    with no resolved EventDate rows are silently excluded (never guessed)."""
    stmt = (
        select(Event, EventDate)
        .join(EventDate, EventDate.event_id == Event.id)
        .where(
            Event.city_id == city_id,
            Event.defunct.is_(False),
            Event.quarantined.is_(False),
            EventDate.start_date <= end,
            EventDate.end_date >= start,
        )
        .order_by(Event.id)
    )
    result = await session.execute(stmt)
    seen: set[str] = set()
    out = []
    for event, _event_date in result.all():
        if event.id in seen:
            continue
        seen.add(event.id)
        out.append(
            EntityEnvelope(
                id=event.id, name=event.name, city_id=event.city_id,
                description=event.description, source_url=event.source_url, confidence=event.confidence,
            )
        )
    return out


async def overlapping_events_by_city(
    session: AsyncSession, city_ids: list[str], start: date, end: date
) -> dict[str, list[EntityEnvelope]]:
    """Bulk variant of `overlapping_events`: one query for a whole candidate
    set instead of one per city -- the routing agent's festival-collision
    check (EC-C-13) loops over every candidate city, and per-city round
    trips at the enriched KB's city count don't fit ROUTE_SEARCH's
    wall-clock budget against a cross-region database. Per-city results are
    identical to calling `overlapping_events` city by city (same filters,
    same ORDER BY Event.id, same first-EventDate dedup; an event belongs to
    exactly one city so the dedup scopes identically)."""
    if not city_ids:
        return {}
    stmt = (
        select(Event, EventDate)
        .join(EventDate, EventDate.event_id == Event.id)
        .where(
            Event.city_id.in_(city_ids),
            Event.defunct.is_(False),
            Event.quarantined.is_(False),
            EventDate.start_date <= end,
            EventDate.end_date >= start,
        )
        .order_by(Event.id)
    )
    result = await session.execute(stmt)
    seen: set[str] = set()
    out: dict[str, list[EntityEnvelope]] = {cid: [] for cid in city_ids}
    for event, _event_date in result.all():
        if event.id in seen:
            continue
        seen.add(event.id)
        out[event.city_id].append(
            EntityEnvelope(
                id=event.id, name=event.name, city_id=event.city_id,
                description=event.description, source_url=event.source_url, confidence=event.confidence,
            )
        )
    return out

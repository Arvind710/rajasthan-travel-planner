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

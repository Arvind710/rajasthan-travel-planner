from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dal.scoring import rating_fields
from app.db.models import Attraction
from app.models.kb import EntityEnvelope


async def open_on(session: AsyncSession, city: str, on_date: date) -> list[EntityEnvelope]:
    """
    Finds attractions open on a specific date in a city.
    Encapsulates closed-day (e.g. closed on Mondays) and festival closure logic.
    """
    # INV-4: an unordered SELECT has no guaranteed row order across separate
    # query executions -- taste-score ties would then break unpredictably in
    # the itinerary packer's stable sort, making "same profile + same KB
    # snapshot" produce different schedules run to run. Order explicitly.
    # EC-E-05/EC-E-09: tombstoned (defunct) and quarantined rows must never be
    # schedulable -- every other DAL search already excludes them; attractions
    # was the one gap, letting a defunct site into the itinerary packer's pool.
    stmt = select(Attraction).where(
        Attraction.city_id == city,
        Attraction.defunct.is_(False),
        Attraction.quarantined.is_(False),
    ).order_by(Attraction.id)
    result = await session.execute(stmt)
    attractions = result.scalars().all()

    open_attractions = []
    weekday = on_date.weekday() # 0 = Monday, 6 = Sunday

    for a in attractions:
        closed = False
        if a.kind_data:
            open_days = a.kind_data.get('open_on')
            if open_days is not None:
                day_names = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
                if day_names[weekday] not in open_days:
                    closed = True

            # EC-C-02: seasonal closures (e.g. Ranthambore's core zones shut
            # Jul-Sep for the monsoon) -- a hard exclusion, never a "maybe"
            # (INV-2). `closed_months` is a list of 1-12 month numbers.
            closed_months = a.kind_data.get('closed_months')
            if closed_months and on_date.month in closed_months:
                closed = True

        if not closed:
            open_attractions.append(
                EntityEnvelope(
                    id=a.id,
                    name=a.name,
                    city_id=a.city_id,
                    geo_lat=a.geo_lat,
                    geo_lon=a.geo_lon,
                    description=a.description,
                    source_url=a.source_url,
                    confidence=a.confidence,
                    kind=a.kind,
                    extra={**(a.kind_data or {}), **rating_fields(a.provenance)},
                )
            )

    return open_attractions

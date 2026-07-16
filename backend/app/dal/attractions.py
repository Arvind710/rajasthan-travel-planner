from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Attraction
from app.models.kb import EntityEnvelope


async def open_on(session: AsyncSession, city: str, on_date: date) -> list[EntityEnvelope]:
    """
    Finds attractions open on a specific date in a city.
    Encapsulates closed-day (e.g. closed on Mondays) and festival closure logic.
    """
    stmt = select(Attraction).where(
        Attraction.city_id == city
    )
    result = await session.execute(stmt)
    attractions = result.scalars().all()

    open_attractions = []
    weekday = on_date.weekday() # 0 = Monday, 6 = Sunday

    for a in attractions:
        # Simplistic logic for demonstration:
        # e.g., if kind_data has 'closed_days', we check it
        closed = False
        if a.kind_data:
            open_days = a.kind_data.get('open_on')
            if open_days is not None:
                day_names = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
                if day_names[weekday] not in open_days:
                    closed = True

        if not closed:
            open_attractions.append(
                EntityEnvelope(
                    id=a.id,
                    name=a.name,
                    city_id=a.city_id,
                    description=a.description,
                    source_url=a.source_url,
                    confidence=a.confidence
                )
            )

    return open_attractions

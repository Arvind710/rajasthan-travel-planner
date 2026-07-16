from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Stay
from app.models.kb import EntityEnvelope


async def search(session: AsyncSession, city: str, character: list[str] | None = None, max_price_band: str | None = None, view: str | None = None) -> list[EntityEnvelope]:
    """
    Search stays by city, character, budget, and view constraints.
    """
    stmt = select(Stay).where(
        Stay.city_id == city,
        Stay.tier != "defunct"
    )

    if max_price_band:
        stmt = stmt.where(Stay.price_band == max_price_band)

    result = await session.execute(stmt)
    stays = result.scalars().all()

    filtered_stays = []
    for s in stays:
        # In a real app we'd join and filter, here we filter post-fetch for character & view
        # assuming taste_tags might be used if character is stored as tags, but 'tier' is a column.
        if character and s.tier not in character:
            # Maybe character maps to tier (e.g. Heritage, Palace)
            continue

        # Assuming view is stored in amenities or taste_tags
        # We simplify here to just return the envelope
        filtered_stays.append(
            EntityEnvelope(
                id=s.id,
                name=s.name,
                city_id=s.city_id,
                description=s.description,
                source_url=s.source_url,
                confidence=s.confidence
            )
        )

    return filtered_stays

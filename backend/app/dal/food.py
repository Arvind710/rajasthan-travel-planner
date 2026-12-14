"""Data-access helpers for the Food & Dining Agent (Phase 5 §4.3).

Restaurant/Dish rows carry no dedicated dietary/street-food/legendary
columns (a real, pre-existing schema gap -- see PROGRESS.md), so this module
reads those attributes off the same generic `taste_tags` table the rest of
the codebase already overloads for structural flags (e.g. itinerary's
"iconic"/"crowded"/"offbeat" tags aren't taste *interests* either). A
restaurant with no tags at all simply has no dietary/street-food signal --
never assumed reliable, per INV-2 (a dietary miss is a bug, not a
preference).
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dal.scoring import rating_fields
from app.db.models import Dish, Restaurant
from app.models.kb import EntityEnvelope

# taste_tags vocabulary this module reads (never written by ingestion yet --
# documented here so a future enrichment pass has a fixed target):
#   dietary_veg / dietary_non_veg / dietary_jain / dietary_vegan /
#   dietary_halal / dietary_gluten_free   (presence = "reliably confirmed")
#   street_stall (weight = street-adventurousness intensity 1-5)
#   legendary_institution (presence = LMB-class local institution)
DIETARY_TAG_PREFIX = "dietary_"
STREET_STALL_TAG = "street_stall"
LEGENDARY_TAG = "legendary_institution"


async def search(session: AsyncSession, city_id: str) -> list[EntityEnvelope]:
    """Non-defunct restaurants in `city_id`."""
    stmt = select(Restaurant).where(Restaurant.city_id == city_id, Restaurant.defunct.is_(False), Restaurant.quarantined.is_(False)).order_by(Restaurant.id)
    result = await session.execute(stmt)
    restaurants = result.scalars().all()
    return [
        EntityEnvelope(
            id=r.id,
            name=r.name,
            city_id=r.city_id,
            geo_lat=r.geo_lat,
            geo_lon=r.geo_lon,
            description=r.description,
            source_url=r.source_url,
            fetched_at=r.fetched_at,
            confidence=r.confidence,
            extra={"cuisine": r.cuisine or "", "price_band": r.price_band or "", **rating_fields(r.provenance)},
        )
        for r in restaurants
    ]


async def dishes_for_city(session: AsyncSession, city_id: str) -> list[EntityEnvelope]:
    """Signature dishes associated with a city (Dish has no restaurant FK in
    the current schema -- matching is by city + taste-tag overlap only)."""
    stmt = select(Dish).where(Dish.city_id == city_id, Dish.defunct.is_(False), Dish.quarantined.is_(False)).order_by(Dish.id)
    result = await session.execute(stmt)
    dishes = result.scalars().all()
    return [
        EntityEnvelope(
            id=d.id,
            name=d.name,
            city_id=d.city_id,
            description=d.description,
            source_url=d.source_url,
            fetched_at=d.fetched_at,
            confidence=d.confidence,
        )
        for d in dishes
    ]

"""Data-access helpers for the Experiences Agent (Phase 5 §4.4)."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Experience, RoyalExperience, Viewpoint
from app.models.kb import EntityEnvelope

# Ethics-filter vocabulary read from Experience.ethics_tags (a real column,
# currently unpopulated by ingestion -- see PROGRESS.md known-debt entries).
# "unethical:*" tags are an absolute exclusion (never configurable-off, per
# §7 guardrails); "welfare_certified" is the opt-in proof a camel/animal
# operator needs to ship at all.
UNETHICAL_TAG_PREFIX = "unethical:"
ELEPHANT_RIDE_TAG = "unethical:elephant_ride"
WELFARE_CERTIFIED_TAG = "welfare_certified"
ANIMAL_OPERATOR_TAG = "animal_operator"
JEEP_ALTERNATIVE_TAG = "jeep_alternative"


async def search(session: AsyncSession, city_id: str) -> list[EntityEnvelope]:
    stmt = select(Experience).where(Experience.city_id == city_id, Experience.defunct.is_(False), Experience.quarantined.is_(False)).order_by(Experience.id)
    result = await session.execute(stmt)
    experiences = result.scalars().all()
    return [
        EntityEnvelope(
            id=e.id,
            name=e.name,
            city_id=e.city_id,
            geo_lat=e.geo_lat,
            geo_lon=e.geo_lon,
            description=e.description,
            source_url=e.source_url,
            fetched_at=e.fetched_at,
            confidence=e.confidence,
            extra={"ethics_tags": e.ethics_tags or [], "booking_window_days": e.booking_window_days},
        )
        for e in experiences
    ]


async def royal_experiences_for(session: AsyncSession, city_id: str) -> list[EntityEnvelope]:
    stmt = select(RoyalExperience).where(RoyalExperience.city_id == city_id, RoyalExperience.defunct.is_(False), RoyalExperience.quarantined.is_(False)).order_by(RoyalExperience.id)
    result = await session.execute(stmt)
    return [
        EntityEnvelope(
            id=e.id, name=e.name, city_id=e.city_id, description=e.description,
            source_url=e.source_url, fetched_at=e.fetched_at, confidence=e.confidence,
            extra={"royal_experience": True},
        )
        for e in result.scalars().all()
    ]


async def viewpoints_for(session: AsyncSession, city_id: str) -> list[EntityEnvelope]:
    stmt = select(Viewpoint).where(Viewpoint.city_id == city_id, Viewpoint.defunct.is_(False), Viewpoint.quarantined.is_(False)).order_by(Viewpoint.id)
    result = await session.execute(stmt)
    return [
        EntityEnvelope(
            id=v.id, name=v.name, city_id=v.city_id, description=v.description,
            source_url=v.source_url, fetched_at=v.fetched_at, confidence=v.confidence,
            extra={"subject": v.subject, "best_time": v.best_time, "best_months": v.best_months, "drone_allowed": v.drone_allowed},
        )
        for v in result.scalars().all()
    ]

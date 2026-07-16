from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import RoadMatrix


class RoadLeg(BaseModel):
    origin: str
    destination: str
    hours: float
    quality: str | None
    scenic_rating: float | None

async def road_hours(session: AsyncSession, city_a: str, city_b: str) -> RoadLeg | None:
    """
    Returns real road hours between two cities.
    """
    stmt = select(RoadMatrix).where(
        RoadMatrix.origin_city_id == city_a,
        RoadMatrix.destination_city_id == city_b
    )
    result = await session.execute(stmt)
    row = result.scalars().first()

    if row:
        return RoadLeg(
            origin=row.origin_city_id,
            destination=row.destination_city_id,
            hours=row.road_hours,
            quality=row.road_quality,
            scenic_rating=row.scenic_rating
        )
    return None

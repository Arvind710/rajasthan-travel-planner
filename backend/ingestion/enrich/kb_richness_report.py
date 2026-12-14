"""Per-city KB richness report -- a repeatable way to measure how much real,
usable data backs each city, and compare cities against each other.

Richness score (transparent, 0-100 per city) = weighted mix of:
  * breadth  : how many of the planner-relevant domains have >=1 row for the
               city (attractions/stays/restaurants/experiences/viewpoints/
               markets) -- a city missing stays or food can't host a real trip.
  * depth    : capped entity counts (diminishing returns past a useful amount).
  * routing  : has climate normals + is connected in the road_matrix.
  * taste    : number of distinct interest dimensions in its taste vector.
Prints a ranked table + KB-wide totals. Read-only.
"""
import asyncio
import logging

from sqlalchemy import func, select

from app.db.models import (
    Attraction,
    City,
    ClimateMonthly,
    Experience,
    Market,
    Restaurant,
    RoadMatrix,
    Stay,
    TasteTag,
    Viewpoint,
)
from app.db.session import async_session_maker

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

DEPTH_DOMAINS = [
    ("att", Attraction), ("stay", Stay), ("rest", Restaurant),
    ("exp", Experience), ("view", Viewpoint), ("mkt", Market),
]
DEPTH_CAP = 15  # rows beyond this add no more "depth" credit


async def _count(session, model, city_id) -> int:
    return (await session.execute(
        select(func.count()).select_from(model).where(model.city_id == city_id)
    )).scalar_one()


async def main() -> None:
    async with async_session_maker() as session:
        cities = (await session.execute(select(City).order_by(City.id))).scalars().all()

        climate_cities = set((await session.execute(
            select(ClimateMonthly.city_id).distinct()
        )).scalars().all())
        road_cities = set((await session.execute(
            select(RoadMatrix.origin_city_id).distinct()
        )).scalars().all())
        taste_dims: dict[str, int] = {}
        for cid, n in (await session.execute(
            select(TasteTag.entity_id, func.count()).where(TasteTag.entity_table == "cities").group_by(TasteTag.entity_id)
        )).all():
            taste_dims[cid] = n

        report = []
        for c in cities:
            counts = {k: await _count(session, model, c.id) for k, model in DEPTH_DOMAINS}
            breadth = sum(1 for k, _ in DEPTH_DOMAINS if counts[k] > 0)          # 0..6
            depth = sum(min(counts[k], DEPTH_CAP) for k, _ in DEPTH_DOMAINS)      # 0..90
            routing = (1 if c.id in climate_cities else 0) + (1 if c.id in road_cities else 0)  # 0..2
            taste = taste_dims.get(c.id, 0)                                       # 0..4

            score = round(
                40 * (breadth / 6)          # breadth is most important
                + 35 * (depth / (DEPTH_CAP * len(DEPTH_DOMAINS)))
                + 10 * (routing / 2)
                + 15 * (min(taste, 4) / 4),
                1,
            )
            report.append((score, c.id, counts, breadth, routing, taste))

        report.sort(reverse=True)
        print(f"\n{'city':16} {'score':>5} {'brd':>3} | att stay rest exp view mkt | rte taste")
        print("-" * 78)
        for score, cid, ct, brd, rte, taste in report:
            print(f"{cid:16} {score:>5} {brd:>3}/6| {ct['att']:3} {ct['stay']:4} {ct['rest']:4} "
                  f"{ct['exp']:3} {ct['view']:4} {ct['mkt']:3} | {rte}/2 {taste}/4")

        scores = [r[0] for r in report]
        rich = sum(1 for s in scores if s >= 60)
        thin = [r[1] for r in report if r[0] < 30]
        print("-" * 78)
        print(f"cities: {len(report)} | rich (>=60): {rich} | mid: {len(report)-rich-len(thin)} | thin (<30): {len(thin)}")
        print(f"thin cities: {thin}")


if __name__ == "__main__":
    asyncio.run(main())

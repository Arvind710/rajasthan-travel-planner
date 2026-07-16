"""
One-off reclassification (same class of bug as reclassify_experiences.py):
rtdc.py's district-page parser dumped a mix of things into wildlife_parks -
genuine reserves/sanctuaries/biological parks, but also generic bookable
safari/ride/boat activities (e.g. "CAMEL SAFARI", "A RIDE AROUND THE RAMSAGAR
SANCTUARY") that belong in experiences, and a few plain urban parks/gardens
with no wildlife framing at all (e.g. "CENTRAL PARK", "Public Park") that
belong in attractions. Preserves all original fields/provenance; only moves
rows whose name is confidently classifiable by pattern - anything ambiguous
is left in wildlife_parks.
"""
import asyncio
import re

from sqlalchemy import select

from app.db.models import Attraction, Experience, WildlifePark
from app.db.session import async_session_maker

# "safari" as a bookable-activity word, but not when it's part of a place's
# own proper name like "Jhalana Safari Park".
ACTIVITY_PATTERN = re.compile(
    r"(safari(?!\s*park)|\bjeep\b|\bcamel\b|dunes bashing|\bboat\b|\bride\b|"
    r"watching at|\bbuffer\b|\bmust\b)",
    re.IGNORECASE,
)
GENERIC_PARK_PATTERN = re.compile(
    r"\b(central park|public park|city park|garden of joy|seven wonder park|sculpture park)\b",
    re.IGNORECASE,
)


async def main() -> None:
    async with async_session_maker() as session:
        result = await session.execute(select(WildlifePark))
        rows = result.scalars().all()

        to_experience = [r for r in rows if ACTIVITY_PATTERN.search(r.name)]
        to_attraction = [
            r for r in rows
            if r not in to_experience and GENERIC_PARK_PATTERN.search(r.name)
        ]

        print(f"Found {len(to_experience)} activity rows -> experiences:")
        for r in to_experience:
            print(f"  - {r.name} ({r.city_id})")
        print(f"Found {len(to_attraction)} generic-park rows -> attractions:")
        for r in to_attraction:
            print(f"  - {r.name} ({r.city_id})")

        for r in to_experience:
            exp = Experience(
                name=r.name,
                slug=(r.slug + "-exp") if r.slug else None,
                city_id=r.city_id,
                region_id=r.region_id,
                geo_lat=r.geo_lat,
                geo_lon=r.geo_lon,
                description=r.description,
                media=r.media,
                provenance=r.provenance,
                source_url=r.source_url,
                source_tier=r.source_tier,
                fetched_at=r.fetched_at,
                confidence=r.confidence,
                search_text=r.search_text,
            )
            session.add(exp)
            await session.delete(r)

        for r in to_attraction:
            attr = Attraction(
                name=r.name,
                slug=(r.slug + "-attr") if r.slug else None,
                city_id=r.city_id,
                region_id=r.region_id,
                geo_lat=r.geo_lat,
                geo_lon=r.geo_lon,
                description=r.description,
                media=r.media,
                provenance=r.provenance,
                source_url=r.source_url,
                source_tier=r.source_tier,
                fetched_at=r.fetched_at,
                confidence=r.confidence,
                search_text=r.search_text,
                kind="other",
            )
            session.add(attr)
            await session.delete(r)

        await session.commit()
        print(f"Moved {len(to_experience)} rows -> experiences, "
              f"{len(to_attraction)} rows -> attractions. "
              f"{len(rows) - len(to_experience) - len(to_attraction)} genuine wildlife_parks rows kept.")


if __name__ == "__main__":
    asyncio.run(main())

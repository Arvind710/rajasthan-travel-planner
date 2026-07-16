"""
One-off reclassification: rtdc.py's district-page parser defaults everything
non-viewpoint/non-wildlife-park to 'attractions', which miscategorizes genuine
bookable activities (safaris, zip lines, camel rides, village tours) that
belong in 'experiences'. This moves only real activity-type rows (not
festivals, which are events, and not museums, which are attractions) for our
8 seed cities, preserving all original fields/provenance.
"""
import asyncio
import re

from sqlalchemy import select

from app.db.models import Attraction, Experience
from app.db.session import async_session_maker

SEED_CITIES = {
    "jaipur", "udaipur", "jodhpur", "jaisalmer",
    "pushkar", "bundi", "ranthambore", "mandawa",
}

ACTIVITY_PATTERN = re.compile(
    r"(hot air balloon|zip line|zip-line|zipline|quad bik|camel ride|camel safari|"
    r"jungle safari|desert safari|camping|village tour|village safari|"
    r"boat ride|boating|rafting|rappelling|paragliding|horse riding|cycling tour|"
    r"heritage walk|walking tour|puppet show|"
    r"light & sound show|sound and light show|son et lumi|elephant ride|"
    r"sightseeing tour|city tours?\b|helicopter joy-rides?|bicycle trip|"
    r"dance show|ropeway|^guda village$|^khejrli village$)",
    re.IGNORECASE,
)


async def main():
    async with async_session_maker() as session:
        result = await session.execute(
            select(Attraction).where(Attraction.city_id.in_(SEED_CITIES))
        )
        candidates = [a for a in result.scalars().all() if ACTIVITY_PATTERN.search(a.name)]

        print(f"Found {len(candidates)} real activity-type rows to reclassify:")
        for a in candidates:
            print(f"  - {a.name} ({a.city_id})")

        for a in candidates:
            exp = Experience(
                name=a.name,
                slug=a.slug + "-exp" if a.slug else None,
                city_id=a.city_id,
                region_id=a.region_id,
                geo_lat=a.geo_lat,
                geo_lon=a.geo_lon,
                description=a.description,
                media=a.media,
                provenance=a.provenance,
                source_url=a.source_url,
                source_tier=a.source_tier,
                fetched_at=a.fetched_at,
                confidence=a.confidence,
                search_text=a.search_text,
            )
            session.add(exp)
            await session.delete(a)

        await session.commit()
        print(f"Moved {len(candidates)} rows from attractions -> experiences.")


if __name__ == "__main__":
    asyncio.run(main())

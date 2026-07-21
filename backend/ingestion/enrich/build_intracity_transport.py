"""Move within-city transport (metro / autos / e-rickshaws / ride-hailing) OUT
of the Transport agent's hardcoded dict and INTO the KB as `practical_intel`
rows -- one "Getting around {City}" row per city, so it's visible, editable
data rather than code. Cities we have specific notes for get them; every other
city gets a reasonable, honest default (autos/e-rickshaws are the mainstay;
Jaipur is the only Rajasthan city with a metro; ride-hailing is limited in
smaller towns) -- so a secondary city still yields a sensible recommendation.
"""
import asyncio
import logging
import urllib.parse
from datetime import datetime, timezone

from sqlalchemy import select

from app.agents.transport import _INTRACITY_DEFAULTS
from app.db.models import City, PracticalIntel
from app.db.session import async_session_maker

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _default_note(city_name: str) -> str:
    return (
        f"No metro (Jaipur is the only Rajasthan city with one). Autos and "
        f"e-rickshaws are the mainstay for getting around {city_name} -- agree "
        f"the fare up front or insist on the meter. Ola/Uber coverage is "
        f"limited in smaller towns, so hotel-arranged taxis are the reliable "
        f"option for day trips and outlying sights."
    )


async def main() -> None:
    now = datetime.now(timezone.utc)
    async with async_session_maker() as session:
        cities = (await session.execute(select(City))).scalars().all()
        existing = {
            p.city_id: p for p in (await session.execute(
                select(PracticalIntel).where(PracticalIntel.name.like("Getting around%"))
            )).scalars().all()
        }
        n = 0
        for c in cities:
            note = _INTRACITY_DEFAULTS.get(c.id) or _default_note(c.name)
            row = existing.get(c.id)
            if row is None:
                row = PracticalIntel(
                    name=f"Getting around {c.name}", slug=f"getting-around-{c.id}", city_id=c.id,
                    source_url="https://en.wikivoyage.org/wiki/" + urllib.parse.quote(c.name.replace(" ", "_")) + "#Get_around",
                    source_tier=2, fetched_at=now,
                )
                session.add(row)
            row.description = note
            n += 1
        await session.commit()
        logger.info("practical_intel: %d 'Getting around' rows written", n)


if __name__ == "__main__":
    asyncio.run(main())

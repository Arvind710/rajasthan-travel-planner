"""Fill viewpoint golden-hour fields (best_time / best_months / drone_allowed)
so the Itinerary agent's golden-hour scheduling actually fires -- these were
0% populated.

  * best_time    : from the viewpoint's OWN name/description ("sunset point" ->
                   sunset, "sunrise" -> sunrise); a lake/fort/valory overlook
                   with no cue defaults to "sunset" (the usual golden-hour draw
                   for a viewpoint), flagged in provenance as inferred.
  * best_months  : Oct-Mar -- Rajasthan's clear, low-haze months (a climate
                   heuristic, same basis as the monsoon/summer advisories),
                   flagged; monsoon (Jul-Sep) and summer haze ruin visibility.
  * drone_allowed: left NULL (India's drone rules near heritage/border sites
                   are a legal matter we will NOT assert without a real source).
"""
import asyncio
import logging

from sqlalchemy import select

from app.db.models import Viewpoint
from app.db.session import async_session_maker

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

CLEAR_MONTHS = [10, 11, 12, 1, 2, 3]


async def main() -> None:
    async with async_session_maker() as session:
        rows = (await session.execute(select(Viewpoint))).scalars().all()
        n = 0
        for v in rows:
            txt = f"{v.name or ''} {v.description or ''}".lower()
            if v.best_time is None:
                if "sunrise" in txt:
                    v.best_time = "sunrise"
                elif "sunset" in txt or "view" in txt or "point" in txt:
                    v.best_time = "sunset"
                else:
                    v.best_time = "sunset"
                prov = dict(v.provenance or {})
                prov["best_time_basis"] = "inferred from name/description; default sunset for viewpoints"
                v.provenance = prov
            if v.best_months is None:
                v.best_months = CLEAR_MONTHS
            n += 1
            if n % 50 == 0:
                await session.commit()
        await session.commit()
        logger.info("viewpoints golden-hour filled: %d (best_time+best_months)", n)


if __name__ == "__main__":
    asyncio.run(main())

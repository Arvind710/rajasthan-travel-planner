"""Give every stay a `price_band` (budget/mid_range/premium/splurge).

Why this matters: `app/dal/stays.py::search` does `if s.price_band not in
price_bands: continue`, and the Accommodation agent always passes a band list
(BANDS_BY_STYLE). So a stay with a NULL price_band is invisible to the planner
entirely -- before this ran, only 9 of ~570 stays were selectable.

Signals, highest-confidence first (all derived from real data already on the
row; a coarse band, not an invented price):
  1. Google `price_level` (provenance.google_price_level) -> band.
  2. Star rating (tier "N-star" / amenities "N_star" / provenance.osm.stars).
  3. Name/tier keywords (palace/heritage -> premium/splurge; hostel/guest
     house -> budget).
  4. Fallback: mid_range (the neutral "unknown" band, so the stay is at least
     selectable; the agent's taste-rank + band-relaxation handle the rest).
Idempotent: recomputes for every stay each run.
"""
import asyncio
import logging
import re

from sqlalchemy import select

from app.db.models import Stay
from app.db.session import async_session_maker

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

_GOOGLE = {0: "budget", 1: "budget", 2: "mid_range", 3: "premium", 4: "splurge"}
_STARS = {5: "splurge", 4: "premium", 3: "mid_range", 2: "budget", 1: "budget"}

_SPLURGE_KW = ("palace", "the oberoi", "oberoi", "taj ", "the leela", "leela", "raffles",
               "five star", "5 star", "5-star", "luxury", "rambagh", "umaid")
_PREMIUM_KW = ("haveli", "heritage", "boutique", "resort", "grand", "fort ", "castle", "4 star", "4-star")
_BUDGET_KW = ("hostel", "backpacker", "dormitory", "dorm", "guest house", "guesthouse",
              "guest-house", "paying guest", "dharamshala", "dharmshala", "lodge", "inn ",
              "budget", "zostel")


def _stars_from(stay) -> int | None:
    hay = " ".join([
        (stay.tier or ""),
        " ".join(stay.amenities or []),
    ]).lower()
    prov = stay.provenance if isinstance(stay.provenance, dict) else {}
    osm = prov.get("osm", {}) if isinstance(prov.get("osm"), dict) else {}
    if osm.get("stars"):
        hay += " " + str(osm["stars"]) + "-star"
    m = re.search(r"(\d)\s*[- ]?star", hay)
    if m:
        return int(m.group(1))
    return None


def _infer(stay) -> str:
    prov = stay.provenance if isinstance(stay.provenance, dict) else {}
    if isinstance(prov.get("google_price_level"), int):
        return _GOOGLE.get(prov["google_price_level"], "mid_range")

    stars = _stars_from(stay)
    if stars in _STARS:
        return _STARS[stars]

    text = f"{stay.name or ''} {stay.tier or ''} {stay.description or ''}".lower()
    if any(k in text for k in _SPLURGE_KW):
        return "splurge"
    if any(k in text for k in _PREMIUM_KW):
        return "premium"
    if any(k in text for k in _BUDGET_KW):
        return "budget"
    return "mid_range"


async def main() -> None:
    async with async_session_maker() as session:
        stays = (await session.execute(select(Stay))).scalars().all()
        from collections import Counter
        dist = Counter()
        n = 0
        for s in stays:
            band = _infer(s)
            if s.price_band != band:
                s.price_band = band
                n += 1
            dist[band] += 1
            if n and n % 200 == 0:
                await session.commit()
        await session.commit()
        logger.info("price_band set on %d stays (changed %d). distribution: %s",
                    len(stays), n, dict(dist))


if __name__ == "__main__":
    asyncio.run(main())

"""Fill `kind_data.visit_duration_minutes` on attractions (was 0%) so the
Itinerary agent's day-packing (`_visit_duration`) can budget real time per
sight instead of a flat default.

Estimated by attraction kind + name cues -- a transparent, category-level
estimate (a fort takes longer than a stepwell), flagged in provenance. Not a
per-site measured fact, but a defensible planning input; Google doesn't expose
a reliable dwell-time field.
"""
import asyncio
import logging
import re

from sqlalchemy import select

from app.db.models import Attraction
from app.db.session import async_session_maker

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# (regex over kind+name, minutes) -- first match wins; ordered specific->general.
RULES: list[tuple[str, int]] = [
    (r"national park|wildlife|sanctuary|zoo|safari", 180),
    (r"fort|castle|citadel|qila|garh", 120),
    (r"palace|mahal", 90),
    (r"museum|gallery|science", 90),
    (r"lake|dam|reservoir|waterfall", 60),
    (r"garden|park|bagh|udyan", 60),
    (r"market|bazaar|bazar|haat", 60),
    (r"stepwell|baori|baoli|kund|well", 30),
    (r"cenotaph|chhatri|chatri|memorial|tomb|mausoleum", 40),
    (r"temple|mandir|shrine|dargah|mosque|masjid|gurudwara|church|ghat", 45),
    (r"archaeological|ruins|monument|gate|pol|tower|minar", 45),
    (r"viewpoint|view point|sunset|sunrise|hill", 45),
]
DEFAULT = 60


def _duration(kind: str, name: str) -> int:
    hay = f"{kind} {name}".lower()
    for pat, mins in RULES:
        if re.search(pat, hay):
            return mins
    return DEFAULT


async def main() -> None:
    async with async_session_maker() as session:
        rows = (await session.execute(select(Attraction))).scalars().all()
        n = 0
        for a in rows:
            kd = dict(a.kind_data or {})
            if kd.get("visit_duration_minutes"):
                continue
            kd["visit_duration_minutes"] = _duration(a.kind or "", a.name or "")
            kd.setdefault("visit_duration_basis", "estimated by attraction kind")
            a.kind_data = kd
            n += 1
            if n % 200 == 0:
                await session.commit()
        await session.commit()
        logger.info("visit_duration_minutes set on %d attractions", n)


if __name__ == "__main__":
    asyncio.run(main())

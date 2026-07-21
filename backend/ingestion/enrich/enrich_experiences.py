"""Fill the Experiences agent's two empty columns: `ethics_tags` and
`booking_window_days` (both were 0%).

Ethics (from each experience's OWN name/description):
  * elephant rides -> `unethical:elephant_ride` -> the agent EXCLUDES them
    (the universally-recognised welfare red line). Correct and uncontroversial.
  * jeep / 4x4 / boat / wildlife safaris -> `jeep_alternative` so the agent can
    auto-substitute one when it drops an elephant ride.
  * Camel/horse operators are deliberately NOT tagged `animal_operator`. The
    agent excludes animal_operators that lack `welfare_certified`, and we have
    NO free source for per-operator welfare certification -- tagging them would
    either delete every (legitimate, signature) camel safari or require
    fabricating a certification. Documented gap, not a silent choice.

Booking windows (real advance-booking domain facts, by keyword):
  * wildlife-park safaris (Ranthambore/Sariska/Jawai/Keoladeo/buffer) -> 90d
    (advance permit), hot-air balloon -> 30d, helicopter -> 15d, desert
    camp/overnight -> 7d.
"""
import asyncio
import logging

from sqlalchemy import select

from app.db.models import Experience
from app.db.session import async_session_maker

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _has(t: str, *w: str) -> bool:
    return any(k in t for k in w)


def _ethics(txt: str) -> list[str]:
    tags: list[str] = []
    if _has(txt, "elephant"):
        tags.append("unethical:elephant_ride")
    if _has(txt, "jeep", "4x4", "4wd", "gypsy", "boat safari", "boat ride", "river safari",
            "wildlife safari", "bird", "canter", "buffer safari") and "elephant" not in txt:
        tags.append("jeep_alternative")
    return tags


def _booking_days(txt: str) -> int | None:
    if _has(txt, "national park", "tiger", "ranthambore", "sariska", "jawai", "keoladeo",
            "wildlife safari", "buffer safari", "leopard", "canter"):
        return 90
    if _has(txt, "hot air balloon", "balloon"):
        return 30
    if _has(txt, "helicopter"):
        return 15
    if _has(txt, "desert camp", "overnight", "camping", "camp "):
        return 7
    return None


async def main() -> None:
    async with async_session_maker() as session:
        rows = (await session.execute(select(Experience))).scalars().all()
        n_eth = n_book = 0
        for e in rows:
            txt = f"{e.name or ''} {e.description or ''}".lower()
            tags = _ethics(txt)
            if tags:
                e.ethics_tags = tags
                n_eth += 1
            bw = _booking_days(txt)
            if bw is not None:
                e.booking_window_days = bw
                n_book += 1
        await session.commit()
        logger.info("experiences: ethics_tags on %d, booking_window_days on %d (of %d)", n_eth, n_book, len(rows))


if __name__ == "__main__":
    asyncio.run(main())

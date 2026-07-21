"""Correct event->city assignments.

The festival-calendar ingestion dumped ~28 of 51 events into `jaipur`
regardless of where the festival actually happens (DESERT FESTIVAL is
Jaisalmer's, PUSHKAR FAIR is Pushkar's, MEWAR FESTIVAL is Udaipur's, etc.),
and left 17 with no city at all. This silently breaks festival-collision
warnings (`app/dal/events.py::overlapping_events` keys on the routed city's
id): a crowd-averse traveller routed through Pushkar during the Fair gets no
warning because the event is tagged `jaipur`.

The correction reads the recognizable place/region token in each event's OWN
name (a textual signal from the source, not outside invention) -> the KB
city_id. Region tokens map to that region's hub city. Genuinely state-wide
festivals with no place token (Gangaur, Teej, Kite, Rajasthan Festival) are
left as-is. Every reassignment is logged.
"""
import asyncio
import logging

from sqlalchemy import select

from app.db.models import City, Event
from app.db.session import async_session_maker

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# token (lowercase, matched as substring in the event name) -> city_id.
# Ordered longest/most-specific first; first hit wins.
TOKEN_TO_CITY: list[tuple[str, str]] = [
    ("pushkar", "pushkar"),
    ("desert festival", "jaisalmer"),
    ("jaisalmer", "jaisalmer"),
    ("ramdev", "jaisalmer"),          # Ramdevra / Pokhran, Jaisalmer dist.
    ("bundi", "bundi"),
    ("kajli teej", "bundi"),          # Kajli Teej is Bundi's
    ("mewar", "udaipur"),
    ("udaipur", "udaipur"),
    ("meera", "chittorgarh"),         # Meera Mahotsav, Chittorgarh
    ("marwar", "jodhpur"),
    ("jodhpur", "jodhpur"),
    ("riff", "jodhpur"),
    ("sacred spirit", "jodhpur"),
    ("kumbhalgarh", "kumbhalgarh-fort"),
    ("mt. abu", "mount_abu"),
    ("mount abu", "mount_abu"),
    ("kolayat", "bikaner"),
    ("momasar", "bikaner"),
    ("karni mata", "bikaner"),        # Deshnok, Bikaner dist.
    ("camel festival", "bikaner"),
    ("bikaner", "bikaner"),
    ("nagaur", "nagaur"),
    ("veer tejaji", "nagaur"),
    ("parbatsar", "nagaur"),
    ("baldev", "nagaur"),             # Merta City, Nagaur dist.
    ("merta", "nagaur"),
    ("abhaneri", "dausa"),
    ("baneshwar", "dungarpur"),
    ("beneshwar", "dungarpur"),
    ("chandrabhaga", "jhalawar"),
    ("gomati sagar", "jhalawar"),
    ("matsya", "alwar"),
    ("ranakpur", "pali"),
    ("jawai", "pali"),
    ("mallinath", "barmer"),
    ("tilwara", "barmer"),
    ("balotra", "barmer"),
    ("dushera", "kota"),              # Kota's famous Dussehra fair
    ("dussehra", "kota"),
    ("kota", "kota"),
    ("gogamedi", "hanumangarh"),
    ("kaila devi", "karauli"),
    ("mahashivaratri animal fair, karauli", "karauli"),
    ("jaswant", "bharatpur"),
    ("braj", "bharatpur"),            # Braj region, Bharatpur/Dholpur belt
    ("phooldol", "bhilwara"),         # Shahpura, Bhilwara dist.
    ("shahpura", "bhilwara"),
]


async def main() -> None:
    async with async_session_maker() as session:
        city_ids = set((await session.execute(select(City.id))).scalars().all())
        events = (await session.execute(select(Event))).scalars().all()

        # City display names, longest first, so an explicit ", Nagaur" in the
        # title wins over a deity/festival token (e.g. "Ramdev Animal Fair,
        # Nagaur" is Nagaur's, not Ramdevra/Jaisalmer's).
        cities = (await session.execute(select(City))).scalars().all()
        name_to_id = sorted(
            ((c.name.lower(), c.id) for c in cities if len(c.name) >= 4),
            key=lambda kv: -len(kv[0]),
        )

        changed = 0
        skipped_no_token = []
        for e in events:
            name = (e.name or "").lower()
            new_city = None
            for cname, cid in name_to_id:  # explicit city name wins
                if cname in name:
                    new_city = cid
                    break
            if new_city is None:
                for token, cid in TOKEN_TO_CITY:
                    if token in name:
                        new_city = cid
                        break
            if new_city is None:
                if not e.city_id:
                    skipped_no_token.append(e.name)
                continue
            if new_city not in city_ids:
                logger.warning("target city %r for %r not in cities table; skipping", new_city, e.name)
                continue
            if e.city_id != new_city:
                logger.info("  %-45s %s -> %s", e.name[:45], e.city_id, new_city)
                e.city_id = new_city
                changed += 1
        await session.commit()
        logger.info("Reassigned %d events. %d left unlocated (no place token -- likely state-wide): %s",
                    changed, len(skipped_no_token), skipped_no_token)


if __name__ == "__main__":
    asyncio.run(main())

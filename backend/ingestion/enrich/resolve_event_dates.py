"""
No code anywhere in Phase 2 ever wrote to event_dates (confirmed via grep and
via the prior ingestion session's history - it was never built, not a
regression). This resolves it: parses event descriptions for explicit
Gregorian dates where present, falling back to an approximate Hindu
lunar-month -> Gregorian-month window for festivals only given in the Hindu
calendar (Chaitra, Phalgun, etc. - genuinely variable year to year without a
panchang, so a month-level window is the honest resolution, not a fabricated
exact day). Produces event_dates rows for the current and next occurrence so
"the coming 12 months" is covered either way.
"""
import asyncio
import calendar
import re
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.models import Event, EventDate
from app.db.session import async_session_maker

GREGORIAN_MONTHS = {
    m.lower(): i
    for i, m in enumerate(
        ["", "January", "February", "March", "April", "May", "June",
         "July", "August", "September", "October", "November", "December"]
    )
    if m
}

# Approximate Gregorian window a Hindu lunisolar month falls in most years.
HINDU_MONTH_APPROX = {
    "chaitra": (3, 4), "vaishakha": (4, 5), "jyeshtha": (5, 6), "jyeshta": (5, 6),
    "ashadha": (6, 7), "shravan": (7, 8), "sawan": (7, 8), "bhadrapada": (8, 9),
    "bhadra": (8, 9), "ashwin": (9, 10), "kartika": (10, 11), "kartik": (10, 11),
    "margashirsha": (11, 12), "pausha": (12, 1), "magh": (1, 2), "maghshirsha": (11, 12),
    "phalgun": (2, 3), "phalguna": (2, 3),
}

# Well-known, fixed-lunar-month festival names that don't always co-occur with
# their Hindu month name in scraped source text (e.g. "Gangaur" rarely says
# "Chaitra"). These are established pan-Indian/Rajasthani calendar facts, not
# guesses - same category of knowledge as HINDU_MONTH_APPROX above, just
# indexed by festival name instead of month name. Checked only against the
# event's own name/description text, so provenance stays grounded in the
# source row, never in facts absent from it. Longer/more specific names first
# so e.g. "kajli teej" wins over the generic "teej" entry.
FESTIVAL_NAME_HINTS: list[tuple[str, tuple[int, int]]] = [
    ("kajli teej", (8, 9)),          # Bhadrapada
    ("hariyali teej", (7, 8)),       # Shravan
    ("teej", (7, 8)),                # generic Teej defaults to the most common referent, Shravan
    ("gangaur", (3, 4)),             # Chaitra
    ("deepawali", (10, 11)),         # Kartik
    ("diwali", (10, 11)),            # Kartik
    ("dussehra", (9, 10)),           # Ashwin
    ("dasara", (9, 10)),
    ("dashahra", (9, 10)),
    ("navratri", (9, 10)),           # Ashwin (Sharad Navratri, the common referent)
    ("navratra", (9, 10)),
    ("holi", (2, 3)),                # Phalgun
    ("janmashtami", (8, 9)),         # Bhadrapada
]
FESTIVAL_NAME_RE = re.compile(
    "|".join(re.escape(name) for name, _ in FESTIVAL_NAME_HINTS), re.IGNORECASE
)

MONTH_RANGE_RE = re.compile(
    r"\b(" + "|".join(GREGORIAN_MONTHS) + r")\b\s*(\d{1,2})?(?:st|nd|rd|th)?"
    r"\s*(?:to|[-–])\s*"
    r"\b(" + "|".join(GREGORIAN_MONTHS) + r")\b\s*(\d{1,2})?(?:st|nd|rd|th)?",
    re.IGNORECASE,
)
SINGLE_MONTH_RE = re.compile(
    r"\b(" + "|".join(m for m in GREGORIAN_MONTHS if m) + r")\b", re.IGNORECASE
)
YEAR_RE = re.compile(r"\b(20\d{2})\b")
HINDU_MONTH_RE = re.compile(
    r"\b(" + "|".join(HINDU_MONTH_APPROX) + r")\b", re.IGNORECASE
)


def month_end_day(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def resolve_windows(event: Event, this_year: int) -> list[tuple[int, datetime, datetime]]:
    """Returns [(year, start, end), ...] candidate windows for this and next year."""
    text = f"{event.name} {event.description or ''}"
    year_hint = YEAR_RE.search(text)
    years = [int(year_hint.group(1))] if year_hint else [this_year, this_year + 1]

    m = MONTH_RANGE_RE.search(text)
    if m:
        start_month = GREGORIAN_MONTHS[m.group(1).lower()]
        start_day = int(m.group(2)) if m.group(2) else 1
        end_month = GREGORIAN_MONTHS[m.group(3).lower()]
        end_day = int(m.group(4)) if m.group(4) else None
        windows = []
        for y in years:
            end_y = y if end_month >= start_month else y + 1
            end_day_resolved = end_day or month_end_day(end_y, end_month)
            windows.append((
                y,
                datetime(y, start_month, start_day),
                datetime(end_y, end_month, end_day_resolved),
            ))
        return windows

    fh = FESTIVAL_NAME_RE.search(text)
    if fh:
        matched_name = fh.group(0).lower()
        start_month, end_month = next(
            window for name, window in FESTIVAL_NAME_HINTS if name == matched_name
        )
        windows = []
        for y in years:
            end_y = y if end_month >= start_month else y + 1
            windows.append((
                y,
                datetime(y, start_month, 1),
                datetime(end_y, end_month, month_end_day(end_y, end_month)),
            ))
        return windows

    hm = HINDU_MONTH_RE.search(text)
    if hm:
        start_month, end_month = HINDU_MONTH_APPROX[hm.group(1).lower()]
        windows = []
        for y in years:
            end_y = y if end_month >= start_month else y + 1
            windows.append((
                y,
                datetime(y, start_month, 1),
                datetime(end_y, end_month, month_end_day(end_y, end_month)),
            ))
        return windows

    sm = SINGLE_MONTH_RE.search(text)
    if sm:
        month = GREGORIAN_MONTHS[sm.group(1).lower()]
        return [
            (y, datetime(y, month, 1),
             datetime(y, month, month_end_day(y, month)))
            for y in years
        ]

    return []


async def main():
    now = datetime.now(timezone.utc)
    async with async_session_maker() as session:
        events = (await session.execute(select(Event))).scalars().all()
        already = {
            (ed.event_id, ed.year)
            for ed in (await session.execute(select(EventDate))).scalars().all()
        }

        added = 0
        unresolved = 0
        for event in events:
            windows = resolve_windows(event, now.year)
            if not windows:
                unresolved += 1
                continue
            for year, start, end in windows:
                if (event.id, year) in already:
                    continue
                session.add(EventDate(event_id=event.id, year=year, start_date=start, end_date=end))
                already.add((event.id, year))
                added += 1

        await session.commit()
        print(f"Resolved dates for {len(events) - unresolved}/{len(events)} events "
              f"({added} event_dates rows added, {unresolved} left unresolved).")


if __name__ == "__main__":
    asyncio.run(main())

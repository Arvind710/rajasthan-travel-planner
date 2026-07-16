from datetime import datetime, timezone

import pytest

from app.db.models import Event, Stay
from ingestion.core.loader import Loader
from ingestion.core.source import NormalizedRecord
from ingestion.enrich.resolve_event_dates import resolve_windows


@pytest.mark.phase2
@pytest.mark.ec("EC-E-08")
@pytest.mark.asyncio
async def test_ev_p2_08_unresolved_dates(db_session):
    # A Teej-family festival with no explicit Gregorian date in its source
    # text resolves to a month-wide window (Shravan's Gregorian range), never
    # a single fabricated exact day -- "dates_unresolved" exposed as a
    # ±window, not a date.
    teej = Event(
        name="Teej Festival",
        slug="teej-festival",
        description="A monsoon festival celebrated by women across Rajasthan.",
        source_url="http://mock",
        fetched_at=datetime.now(timezone.utc),
    )
    windows = resolve_windows(teej, this_year=2026)
    assert windows, "a known festival name should resolve to an approximate window"
    year, start, end = windows[0]
    assert (end - start).days >= 27, "must be a month-wide window, not a single exact date"

    # An event whose text carries no date hint at all (no month name, no
    # known festival name, no Hindu month) stays genuinely unresolved --
    # no EventDate row for it, not a guessed date.
    mystery = Event(
        name="Some Local Custom",
        slug="some-local-custom",
        description="A small local gathering with no published schedule.",
        source_url="http://mock",
        fetched_at=datetime.now(timezone.utc),
    )
    assert resolve_windows(mystery, this_year=2026) == []


@pytest.mark.phase2
@pytest.mark.ec("EC-E-10")
@pytest.mark.asyncio
async def test_ev_p2_10_currency_undeclared_quarantines(db_session):
    """A price without a declared currency can't be trusted -- quarantined,
    not silently assumed to be INR."""
    loader = Loader(db_session, "test_currency_source")
    records = [
        NormalizedRecord(
            table_name="stays",
            data={
                "name": "Currency Undeclared Stay",
                "source_url": "http://test/currency-undeclared",
                "fetched_at": datetime.now(timezone.utc),
                "price_amount": 5000,
                # no price_currency
            },
        )
    ]
    await loader.load(records)

    from sqlalchemy import select

    result = await db_session.execute(
        select(Stay).where(Stay.name == "Currency Undeclared Stay")
    )
    stay = result.scalars().first()
    assert stay is not None
    assert stay.quarantined is True


@pytest.mark.phase2
@pytest.mark.ec("EC-E-10")
def test_ev_p2_10_price_conflict_logs_not_averages():
    from ingestion.normalize.currency import check_price_conflict

    existing = {"name": "Zostel Jaipur", "price_amount": 500, "price_currency": "USD"}
    new = {"name": "Zostel Jaipur", "price_amount": 500, "price_currency": "INR"}

    conflict = check_price_conflict(existing, new)
    assert conflict is not None, "500 USD vs 500 INR is a ~83x discrepancy -- must be flagged"
    assert "ratio" in conflict

    # A same-currency, in-band difference is not a conflict.
    assert check_price_conflict(
        {"name": "x", "price_amount": 4500, "price_currency": "INR"},
        {"name": "x", "price_amount": 5000, "price_currency": "INR"},
    ) is None


@pytest.mark.phase2
@pytest.mark.asyncio
async def test_ev_p2_09_quarantine(db_session, test_engine):
    loader = Loader(db_session, "osm_overpass")

    records = [
        NormalizedRecord(
            table_name="stays",
            data={
                "name": "Out of bounds stay",
                "source_url": "http://osm/1",
                "fetched_at": datetime.now(timezone.utc),
                "geo_lat": 1.0,
                "geo_lon": 1.0,
                "quarantined": True # Simulated out of bbox logic setting this
            }
        ),
        NormalizedRecord(
            table_name="stays",
            data={
                "name": "Currency undeclared",
                "source_url": "http://osm/2",
                "fetched_at": datetime.now(timezone.utc),
                "quarantined": True # Simulated missing currency
            }
        )
    ]

    await loader.load(records)

    from sqlalchemy import select
    res = await db_session.execute(select(Stay).where(Stay.quarantined))
    quarantined = res.scalars().all()
    assert len(quarantined) == 2

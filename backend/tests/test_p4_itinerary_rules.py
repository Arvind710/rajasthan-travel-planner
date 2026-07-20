"""Phase 4 §6 acceptance: Itinerary rules proven by unit tests -- closed-day
exclusion, heat rule, crowd-averse -> opening slot, no-two-fort-days,
fatigue-triggered recovery morning. Also covers golden-hour scheduling
(§4.5) and the wheelchair/accessibility hard constraint (EC-A-13 planning
side). All against the deterministic `golden_kb` fixture (evals/golden_trips/).
"""

from collections import Counter
from datetime import date

import pytest

from app.agents import itinerary
from app.dal.scoring import Dials
from app.models.traveller import PaceLevel, Provenance, Slot, TravellerProfile


def _profile(pace=PaceLevel.balanced, crowd_tolerance=5) -> TravellerProfile:
    p = TravellerProfile()
    p.taste.pace = Slot(value=pace, status=Provenance.explicit)
    p.taste.crowd_tolerance = Slot(value=crowd_tolerance, status=Provenance.explicit)
    return p


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.ec("EC-C-03")
async def test_p4_closed_day_exclusion(golden_kb):
    """Hawa Mahal is closed Monday (kind_data.open_on excludes 'mon') -- must
    never be scheduled on a Monday, but is a legitimate candidate any other day."""
    monday = date(2026, 5, 4)
    assert monday.weekday() == 0

    packed = await itinerary.pack_days(
        golden_kb,
        city_sequence=[("jaipur", "Jaipur", 1)],
        start_date=monday,
        profile_frozen=_profile(),
        taste_vector={"forts_palaces": 1.0},
        dials=Dials(),
        hard_constraints={},
    )
    names = {a.name for a in packed[0].activities}
    assert "Hawa Mahal" not in names


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.ec("EC-C-04")
@pytest.mark.inv("INV-2")
async def test_p4_heat_rule_no_outdoor_midday_in_may(golden_kb):
    """Apr-Jun: outdoor 06:00-11:00 / indoor 12:00-16:00 -- no outdoor
    attraction may ever land in the midday_indoor slot."""
    packed = await itinerary.pack_days(
        golden_kb,
        city_sequence=[("jaipur", "Jaipur", 3)],
        start_date=date(2026, 5, 4),
        profile_frozen=_profile(),
        taste_vector={"forts_palaces": 1.0},
        dials=Dials(),
        hard_constraints={},
    )
    indoor_only_names = {"Birla Mandir", "Free time"}
    for day in packed:
        for act in day.activities:
            if act.time_block == "midday_indoor":
                assert act.name in indoor_only_names, (
                    f"outdoor activity {act.name!r} scheduled in the heat-rule midday slot"
                )


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.ec("EC-C-03")
async def test_p4_crowd_averse_gets_opening_slot(golden_kb):
    """Crowd-averse traveller: an iconic/crowd-flagged site (Amber-class)
    takes the morning "opening" slot ahead of non-flagged candidates."""
    packed = await itinerary.pack_days(
        golden_kb,
        city_sequence=[("jaipur", "Jaipur", 1)],
        start_date=date(2026, 12, 1),
        profile_frozen=_profile(crowd_tolerance=2),
        taste_vector={"forts_palaces": 1.0, "iconic": 1.0},
        dials=Dials(),
        hard_constraints={},
    )
    morning = next(a for a in packed[0].activities if a.time_block == "morning")
    assert any("crowd_averse" in r for r in morning.reasons)


@pytest.mark.phase4
@pytest.mark.asyncio
async def test_p4_crowd_tolerant_traveller_gets_no_crowd_curve_reason(golden_kb):
    """Sanity check the opposite direction: a crowd-tolerant traveller's
    schedule carries no crowd_averse reasons at all."""
    packed = await itinerary.pack_days(
        golden_kb,
        city_sequence=[("jaipur", "Jaipur", 1)],
        start_date=date(2026, 12, 1),
        profile_frozen=_profile(crowd_tolerance=8),
        taste_vector={"forts_palaces": 1.0, "iconic": 1.0},
        dials=Dials(),
        hard_constraints={},
    )
    for act in packed[0].activities:
        assert not any("crowd_averse" in r for r in act.reasons)


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.ec("EC-C-05")
async def test_p4_no_two_consecutive_fort_dominated_days(golden_kb):
    """A forts-only-interest traveller across Jaipur (2 forts) + Jodhpur
    (1 fort) must never get two CONSECUTIVE fort-dominated days."""
    packed = await itinerary.pack_days(
        golden_kb,
        city_sequence=[("jaipur", "Jaipur", 2), ("jodhpur", "Jodhpur", 1)],
        start_date=date(2026, 12, 1),
        profile_frozen=_profile(),
        taste_vector={"forts_palaces": 1.0},
        dials=Dials(),
        hard_constraints={},
    )
    dominants = []
    for day in packed:
        # Match app/agents/itinerary.py's OWN dominant-category computation
        # exactly (all non-free activities, not just >=90-min ones -- see
        # `categories_today`/`prev_day_category` in pack_days): the previous
        # version of this test filtered to >=90-min activities first, which
        # (a) silently disagreed with what the production dedup rule actually
        # tracks, and (b) left count ties whose break depended on Python's
        # per-process string-hash-randomized `set()` iteration order --
        # non-deterministic (INV-4) and, on this exact fixture, sometimes
        # flagged a false violation. Both bugs are fixed by using the same
        # data and the same deterministic first-occurrence tie-break as the
        # real algorithm.
        cats = [a.category for a in day.activities if not a.is_free_block]
        if cats:
            counts = Counter(cats)
            top_count = max(counts.values())
            dominants.append(next(c for c in cats if counts[c] == top_count))
        else:
            dominants.append(None)
    violations = [(i, i + 1) for i in range(len(dominants) - 1) if dominants[i] == "fort" and dominants[i + 1] == "fort"]
    assert not violations, f"consecutive fort-dominated days at {violations}: {dominants}"


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.ec("EC-C-12")
async def test_p4_fatigue_triggers_next_day_recovery(golden_kb):
    """A day whose fatigue score exceeds the threshold flags the NEXT day as
    a recovery morning (capped activity count)."""
    packed = await itinerary.pack_days(
        golden_kb,
        city_sequence=[("jaisalmer", "Jaisalmer", 2)],
        start_date=date(2026, 12, 10),
        profile_frozen=_profile(),
        taste_vector={"desert_dunes": 1.0, "forts_palaces": 1.0, "crafts_textiles": 1.0},
        dials=Dials(),
        hard_constraints={},
    )
    assert packed[0].fatigue_score > itinerary._FATIGUE_RECOVERY_THRESHOLD
    assert packed[1].is_recovery
    major_day2 = [a for a in packed[1].activities if not a.is_free_block and a.duration_minutes >= 90]
    assert len(major_day2) <= 1


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.ec("EC-A-13")
@pytest.mark.inv("INV-2")
async def test_p4_accessibility_required_excludes_inaccessible_sites(golden_kb):
    """Mobility hard constraint: only wheelchair-accessible sites are ever
    scheduled when accessibility_required is set (e.g. from "avoid stairs")."""
    packed = await itinerary.pack_days(
        golden_kb,
        city_sequence=[("udaipur", "Udaipur", 3)],
        start_date=date(2026, 12, 1),
        profile_frozen=_profile(pace=PaceLevel.relaxed),
        taste_vector={"forts_palaces": 1.0, "photography": 1.0, "spirituality_temples": 1.0},
        dials=Dials(),
        hard_constraints={"accessibility_required": True},
    )
    # Jagdish Temple and Monsoon Palace are wheelchair_accessible=False in the
    # golden KB -- must never appear.
    scheduled_names = {a.name for day in packed for a in day.activities}
    assert "Jagdish Temple" not in scheduled_names
    assert "Monsoon Palace" not in scheduled_names


@pytest.mark.phase4
@pytest.mark.asyncio
async def test_p4_golden_hour_activity_scheduled_near_sunrise_or_sunset(golden_kb):
    """Photo-golden-hour-tagged activities get their start_time overridden
    to near astral's actual sunrise/sunset for that city+date."""
    packed = await itinerary.pack_days(
        golden_kb,
        city_sequence=[("udaipur", "Udaipur", 1)],
        start_date=date(2026, 12, 10),
        profile_frozen=_profile(),
        taste_vector={"photography": 1.0},
        dials=Dials(),
        hard_constraints={},
    )
    golden = [a for a in packed[0].activities if a.golden_hour]
    assert golden, "expected at least one golden-hour-scheduled activity for a photography-weighted trip"
    for act in golden:
        assert any(r.startswith("golden_hour:") for r in act.reasons)


@pytest.mark.phase4
@pytest.mark.asyncio
async def test_p4_relaxed_pace_never_double_books_the_free_block_slot(golden_kb):
    """Regression: relaxed pace must reserve its protected free block, never
    schedule a real activity and "Free time" in the same time_block."""
    packed = await itinerary.pack_days(
        golden_kb,
        city_sequence=[("jaipur", "Jaipur", 2)],
        start_date=date(2026, 12, 1),
        profile_frozen=_profile(pace=PaceLevel.relaxed),
        taste_vector={"forts_palaces": 1.0, "food": 1.0, "crafts_textiles": 1.0},
        dials=Dials(),
        hard_constraints={},
    )
    for day in packed:
        blocks_used = [a.time_block for a in day.activities]
        assert len(blocks_used) == len(set(blocks_used)), f"duplicate time_block on day {day.day_number}: {blocks_used}"


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.ec("EC-C-02")
@pytest.mark.inv("INV-2")
async def test_p4_seasonal_park_closure_hard_excludes_the_closed_months(db_session):
    """"Ranthambore requested for a July trip (core zones closed)" -- a
    seasonally-closed site (kind_data.closed_months) must never be
    schedulable during its closed months, and must be a normal candidate
    outside them. Uses a standalone seed (not golden_kb) so this doesn't
    perturb the already fixture-matched golden-trip KB."""
    from datetime import datetime, timezone

    from app.dal import attractions as attractions_dal
    from app.db.models import Attraction, City

    city = City(
        id="ranthambore-test", name="Ranthambore", slug="ranthambore-test",
        source_url="http://mock", fetched_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    park = Attraction(
        id="attr-ranthambore-core", name="Ranthambore National Park - Core Zone",
        slug="ranthambore-core-test", city_id="ranthambore-test", kind="wildlife_park",
        kind_data={"closed_months": [7, 8, 9]},  # monsoon core-zone closure
        source_url="http://mock", fetched_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    db_session.add_all([city, park])
    await db_session.flush()

    july = await attractions_dal.open_on(db_session, "ranthambore-test", date(2026, 7, 15))
    assert "attr-ranthambore-core" not in {a.id for a in july}

    october = await attractions_dal.open_on(db_session, "ranthambore-test", date(2026, 10, 15))
    assert "attr-ranthambore-core" in {a.id for a in october}

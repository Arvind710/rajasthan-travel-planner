"""Phase 4 §6 acceptance: routing audit -- chosen circuit's total road hours
never exceed the cap (EC-C-01), and rejected_options names >=1 city with a
quantified reason. Against the deterministic `golden_kb` fixture.
"""

import pytest

from app.agents import profile as profile_agent
from app.agents import routing
from app.dal.routing import road_matrix_for
from app.models.traveller import PaceLevel
from app.orchestrator.blackboard import Blackboard
from evals.golden_trips.personas import GOLDEN_PERSONAS


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.ec("EC-C-01")
@pytest.mark.inv("INV-2")
async def test_p4_every_circuit_respects_the_drive_hour_cap(golden_kb):
    bb = Blackboard(trip_id="t-cap", profile=GOLDEN_PERSONAS["domestic_weekender"])
    profile_agent.freeze(bb)
    dials = profile_agent.compute_dials(bb.profile_frozen)
    candidates = await routing.score_cities(golden_kb, bb.taste_vector, dials)
    await routing.annotate_schedulable_units(golden_kb, candidates)
    road_hours = await road_matrix_for(golden_kb, [c.id for c in candidates])

    hc = bb.hard_constraints
    audits = routing.enumerate_circuits(
        candidates, road_hours,
        total_nights=hc["trip_duration"], max_drive_hours_per_day=hc["max_drive_hours_per_day"],
        pace=bb.profile_frozen.taste.pace.value, open_jaw_allowed=False,
    )
    assert audits, "expected at least one feasible circuit"
    cap = hc["trip_duration"] * hc["max_drive_hours_per_day"]
    for a in audits:
        assert a.total_road_hours <= cap + 1e-9, f"{a.candidate_id} exceeds the drive cap: {a.total_road_hours} > {cap}"


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.ec("EC-C-01")
async def test_p4_rejected_cities_carry_a_quantified_reason(golden_kb):
    bb = Blackboard(trip_id="t-rejected", profile=GOLDEN_PERSONAS["domestic_weekender"])
    profile_agent.freeze(bb)
    dials = profile_agent.compute_dials(bb.profile_frozen)
    candidates = await routing.score_cities(golden_kb, bb.taste_vector, dials)
    await routing.annotate_schedulable_units(golden_kb, candidates)
    road_hours = await road_matrix_for(golden_kb, [c.id for c in candidates])

    hc = bb.hard_constraints
    audits = routing.enumerate_circuits(
        candidates, road_hours,
        total_nights=hc["trip_duration"], max_drive_hours_per_day=hc["max_drive_hours_per_day"],
        pace=bb.profile_frozen.taste.pace.value, open_jaw_allowed=False,
    )
    winner = audits[0]
    rejected = routing.annotate_rejected_cities(winner, candidates, hc["max_drive_hours_per_day"])
    assert len(rejected) >= 1
    for r in rejected:
        assert r.city not in winner.city_sequence
        assert r.reason  # non-empty, quantified/explained


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.ec("EC-C-08")
@pytest.mark.inv("INV-4")
async def test_p4_circuit_enumeration_is_deterministic(golden_kb):
    """Same profile + same KB snapshot => identical route/scores (INV-4).
    Repeats the exact enumeration twice against the same fixture data."""
    bb = Blackboard(trip_id="t-det", profile=GOLDEN_PERSONAS["international_couple"])
    profile_agent.freeze(bb)
    dials = profile_agent.compute_dials(bb.profile_frozen)
    candidates = await routing.score_cities(golden_kb, bb.taste_vector, dials)
    await routing.annotate_schedulable_units(golden_kb, candidates)
    road_hours = await road_matrix_for(golden_kb, [c.id for c in candidates])
    hc = bb.hard_constraints

    def _run():
        return routing.enumerate_circuits(
            candidates, road_hours,
            total_nights=hc["trip_duration"], max_drive_hours_per_day=hc["max_drive_hours_per_day"],
            pace=bb.profile_frozen.taste.pace.value, open_jaw_allowed=True,
        )

    first = _run()
    second = _run()
    assert [a.model_dump() for a in first] == [a.model_dump() for a in second]


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.ec("EC-C-14")
async def test_p4_no_kb_road_data_never_invents_hours(golden_kb):
    """A city pair entirely missing from road_matrix must never appear
    linked in a circuit (INV-1: never invent facts) -- verified by only
    passing in a partial road_hours dict."""
    bb = Blackboard(trip_id="t-gap", profile=GOLDEN_PERSONAS["domestic_weekender"])
    profile_agent.freeze(bb)
    dials = profile_agent.compute_dials(bb.profile_frozen)
    candidates = await routing.score_cities(golden_kb, bb.taste_vector, dials)
    await routing.annotate_schedulable_units(golden_kb, candidates)

    # Empty road matrix -- every multi-city leg is "unknown".
    audits = routing.enumerate_circuits(
        candidates, {},
        total_nights=3, max_drive_hours_per_day=6, pace=PaceLevel.balanced, open_jaw_allowed=True,
    )
    # Only single-city (0-leg) circuits can be feasible with zero road data.
    assert audits
    for a in audits:
        assert len(a.city_sequence) == 1


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.ec("EC-C-09")
async def test_p4_sparse_city_coverage_pruning(golden_kb):
    """A city with too little schedulable content for the nights it would
    receive is pruned rather than shipping a hollow multi-night stay."""
    bb = Blackboard(trip_id="t-sparse", profile=GOLDEN_PERSONAS["international_couple"])
    profile_agent.freeze(bb)
    dials = profile_agent.compute_dials(bb.profile_frozen)
    candidates = await routing.score_cities(golden_kb, bb.taste_vector, dials)
    await routing.annotate_schedulable_units(golden_kb, candidates)
    road_hours = await road_matrix_for(golden_kb, [c.id for c in candidates])

    pushkar = next(c for c in candidates if c.name == "Pushkar")
    # golden KB fixture: 2 Pushkar attractions + 1 offbeat attraction (Phase 9
    # EV-P9-02: Merta Road Stepwell) + 1 offbeat experience (village walk).
    assert pushkar.schedulable_units == 4

    audits = routing.enumerate_circuits(
        candidates, road_hours,
        total_nights=9, max_drive_hours_per_day=8, pace=PaceLevel.balanced, open_jaw_allowed=True,
    )
    for a in audits:
        if "Pushkar" in a.nights_per_city:
            # 4 units / 2-per-night floor => at most 2 nights ever survive pruning.
            assert a.nights_per_city["Pushkar"] <= 2


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.ec("EC-C-13")
@pytest.mark.inv("INV-2")
async def test_p4_festival_collision_drops_the_city_for_a_crowd_averse_traveller(db_session):
    """"Festival collision: crowd-averse traveller, dates hit Pushkar Mela in
    Pushkar" -- with fixed dates, the city is dropped with an explicit,
    quantified reason. Standalone seed (not golden_kb) so this doesn't
    perturb the already fixture-matched golden-trip KB."""
    from datetime import date as _date
    from datetime import datetime, timezone

    from app.agents.routing import CityCandidate, drop_festival_conflicted_cities
    from app.db.models import Event, EventDate

    event = Event(
        id="event-pushkar-mela-test", name="Pushkar Camel Fair", slug="pushkar-camel-fair-test",
        city_id="pushkar-test", source_url="http://mock", fetched_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    event_date = EventDate(
        # EventDate.start_date/end_date are naive DateTime columns (no tz).
        event_id="event-pushkar-mela-test", year=2026,
        start_date=datetime(2026, 11, 20), end_date=datetime(2026, 11, 28),
    )
    db_session.add_all([event, event_date])
    await db_session.flush()

    candidates = [
        CityCandidate(id="pushkar-test", name="Pushkar", ideal_nights=1, taste_fit=0.5),
        CityCandidate(id="jaipur-test", name="Jaipur", ideal_nights=3, taste_fit=0.5),
    ]

    # Crowd-averse (<=3), dates squarely inside the fair -- Pushkar dropped.
    kept, dropped = await drop_festival_conflicted_cities(
        db_session, candidates,
        start_date=_date(2026, 11, 22), end_date=_date(2026, 11, 24), crowd_tolerance=2,
    )
    assert {c.name for c in kept} == {"Jaipur"}
    assert len(dropped) == 1
    assert dropped[0].city == "Pushkar"
    assert "Pushkar Camel Fair" in dropped[0].reason

    # Crowd-tolerant traveller: unaffected, nothing dropped.
    kept2, dropped2 = await drop_festival_conflicted_cities(
        db_session, candidates,
        start_date=_date(2026, 11, 22), end_date=_date(2026, 11, 24), crowd_tolerance=8,
    )
    assert {c.name for c in kept2} == {"Pushkar", "Jaipur"}
    assert dropped2 == []

    # Dates outside the fair window: unaffected even for a crowd-averse traveller.
    kept3, dropped3 = await drop_festival_conflicted_cities(
        db_session, candidates,
        start_date=_date(2026, 3, 1), end_date=_date(2026, 3, 5), crowd_tolerance=2,
    )
    assert {c.name for c in kept3} == {"Pushkar", "Jaipur"}
    assert dropped3 == []

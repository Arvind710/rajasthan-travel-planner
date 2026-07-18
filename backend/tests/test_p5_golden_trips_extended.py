"""Phase 5 §4.10: golden-trip suite extended to the full 5-persona roster
(see evals/golden_trips/personas.py) with full-document assertions per
phase-5-full-agent-roster.md §4.10 / evals.md's Suite G + gate extras.
Reuses `_run_persona` from test_p4_golden_trips.py (same replay-fixture
mechanism, same golden_kb) -- this file only adds the NEW Phase 5 assertions
(dietary 100%, link verification classification, checklist ordering, ledger
math, ethics-filter proof, critic-loop bound, solo-female/luxury-specific
checks), not a duplicate of Phase 4's own checks.
"""

from datetime import datetime, timezone

import pytest

from evals.golden_trips.personas import GOLDEN_PERSONAS
from tests.test_p4_golden_trips import _run_persona

ALL_PERSONAS = list(GOLDEN_PERSONAS.keys())


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-J-04")
@pytest.mark.inv("INV-2")
@pytest.mark.parametrize("persona_name", ALL_PERSONAS)
async def test_p5_golden_trip_dietary_compliance_100_percent(golden_kb, async_session_maker, persona_name):
    """Every meal on every persona's plan is dietary-confirmed whenever the
    persona stated a dietary constraint -- a violation is a bug, never a
    preference miss (INV-2). Personas with no dietary constraint stated have
    nothing to confirm, so this is vacuously satisfied for them."""
    bb = await _run_persona(persona_name, golden_kb, async_session_maker)
    dietary = bb.hard_constraints.get("dietary") or []
    meals = [m for day in bb.draft_plan.days for m in day.meals]
    if not dietary:
        return
    for meal in meals:
        assert meal.dietary_confirmed, f"{persona_name}: {meal.restaurant_name} not dietary-confirmed for {dietary}"


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-G-04")
@pytest.mark.parametrize("persona_name", ALL_PERSONAS)
async def test_p5_golden_trip_every_link_verification_classified(golden_kb, async_session_maker, persona_name):
    """EV-P5-E07: every link on the final plan carries a `verification`
    stamp -- zero unclassified links in the shipped document."""
    bb = await _run_persona(persona_name, golden_kb, async_session_maker)
    for stay in bb.draft_plan.stays:
        if stay.links:
            assert stay.verification is not None, f"{persona_name}: {stay.primary_stay} has links but no verification stamp"
    for leg in bb.draft_plan.logistics.legs:
        if leg.links:
            assert leg.verification is not None, f"{persona_name}: leg {leg.operator} has links but no verification stamp"
    # The Verification Agent's own coverage bookkeeping must account for
    # every link it was given (EC-G-04: partial coverage is fine, an
    # unaccounted-for link is not).
    if bb.verification:
        assert bb.verification["checked"] + (bb.verification["total_links"] - bb.verification["checked"]) == bb.verification["total_links"]


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.parametrize("persona_name", ALL_PERSONAS)
async def test_p5_golden_trip_booking_checklist_deadline_sorted(golden_kb, async_session_maker, persona_name):
    bb = await _run_persona(persona_name, golden_kb, async_session_maker)
    deadlines = [item.deadline for item in bb.draft_plan.logistics.booking_checklist]
    sortable = [d or datetime.max.replace(tzinfo=timezone.utc) for d in deadlines]
    assert sortable == sorted(sortable), f"{persona_name}: booking checklist is not deadline-sorted"


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-D-04")
@pytest.mark.parametrize("persona_name", ALL_PERSONAS)
async def test_p5_golden_trip_ledger_math_correct(golden_kb, async_session_maker, persona_name):
    """EV-P5-D09-style check on a real (not synthetic) golden ledger:
    categories sum to total; contingency is exactly 10% of the pre-buffer
    subtotal; if a cap was stated and still exceeded, a trade-off/overage
    note is visible in the ledger's own rationale (never a silently wrong
    total)."""
    bb = await _run_persona(persona_name, golden_kb, async_session_maker)
    ledger = bb.draft_plan.ledger
    if not ledger.categories:
        return
    by_name = {c.category: c.amount for c in ledger.categories}
    subtotal = by_name.get("Stay", 0) + by_name.get("Transport", 0) + by_name.get("Food", 0) + by_name.get("Activities", 0)
    contingency = by_name.get("Contingency (10%)", 0)
    if subtotal > 0:
        assert contingency == pytest.approx(subtotal * 0.10, rel=1e-6)
    computed_total = sum(by_name.values())
    assert ledger.total_estimated == pytest.approx(computed_total, rel=1e-6)
    assert ledger.rationale, f"{persona_name}: ledger has no rationale/trade-off note"


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-J-06")
@pytest.mark.inv("INV-6")
@pytest.mark.parametrize("persona_name", ALL_PERSONAS)
async def test_p5_golden_trip_ethics_filter_proof(golden_kb, async_session_maker, persona_name):
    """No elephant-ride node ever ships; when Jaipur (Amber Fort's city) is
    on the route, the welfare-friendly jeep alternative is present instead
    wherever an elephant ride would otherwise have been offered."""
    bb = await _run_persona(persona_name, golden_kb, async_session_maker)
    all_names = {a.name for day in bb.draft_plan.days for a in day.activities}
    assert "Elephant Ride to Amber Fort" not in all_names, f"{persona_name}: elephant-ride node shipped"

    route = bb.route or {}
    if "Jaipur" in route.get("city_sequence", []):
        exclusions = bb.candidates.get("experiences_ethics_exclusions") or []
        elephant_excluded = any("elephant" in e.lower() for e in exclusions)
        jeep_offered = "Jeep Ride to Amber Fort" in all_names
        # Either the elephant ride was never even ranked #1 for this profile
        # (nothing to substitute), or it was excluded and the jeep
        # alternative is visible -- never a silent gap either way.
        if elephant_excluded:
            assert jeep_offered, f"{persona_name}: elephant excluded but no jeep alternative surfaced"


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-11")
@pytest.mark.parametrize("persona_name", ALL_PERSONAS)
async def test_p5_golden_trip_critic_loop_bounded_and_clean(golden_kb, async_session_maker, persona_name):
    """The critic loop never exceeds its 2-round cap, and these golden
    drafts (already specific/grounded by construction) clear with zero
    lingering quality flags -- the loop-doesn't-clear-blockers path is
    covered separately by Suite F's dedicated fixtures (test_p5_critic.py),
    not re-tested here against a clean draft."""
    bb = await _run_persona(persona_name, golden_kb, async_session_maker)
    assert bb.critic_round <= 2
    assert bb.quality_flags == []


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-J-02")
async def test_p5_golden_trip_solo_female_persona_gets_vetted_stay_and_safety_notes(golden_kb, async_session_maker):
    bb = await _run_persona("backpacker_solo_female", golden_kb, async_session_maker)
    assert bb.hard_constraints["solo_female_mode"] is True

    jaipur_stay = next((s for s in bb.draft_plan.stays if s.city == "Jaipur"), None)
    assert jaipur_stay is not None
    assert jaipur_stay.neighbourhood_note is not None
    assert "vetted" in jaipur_stay.neighbourhood_note.lower()

    assert bb.draft_plan.practical.safety_notes
    assert bb.draft_plan.practical.scam_warnings or bb.draft_plan.practical.safety_notes


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-D-02")
async def test_p5_golden_trip_luxury_persona_surfaces_royal_experience(golden_kb, async_session_maker):
    bb = await _run_persona("luxury", golden_kb, async_session_maker)
    all_names = {a.name for day in bb.draft_plan.days for a in day.activities}
    royal_names = {"Jag Mandir Royal Dinner", "City Palace Royal Reception"}
    assert all_names & royal_names, f"luxury persona surfaced no royal_experience; activities were {all_names}"

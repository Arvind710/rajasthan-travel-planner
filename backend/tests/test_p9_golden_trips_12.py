"""Phase 9 §4.1 / EV-P9-02: assertions specific to the 7 personas added to
extend golden trips v0 (5 personas) to the full 12-persona roster (see
`evals/golden_trips/personas.py`). The generic full-document rubric (dietary,
budget, ethics, verification, ledger, critic-loop, hallucination gate,
closed-day, drive-cap) already runs against all 12 via
`tests/test_p4_golden_trips.py` and `tests/test_p5_golden_trips_extended.py`
(both parametrize over `GOLDEN_PERSONAS.keys()`) -- this file only adds the
NEW persona-specific claims from phase-9-evaluation-and-launch.md §4.1:
photography-enthusiast golden-hour, backpacker hostel tiers, and the
repeat-visitor offbeat-weighting proof (>=40% non-classic-circuit activities
at iconic_offbeat_dial>=7), plus age-gate/wheelchair/dietary coverage for the
other 4 new personas.

Every full-pipeline assertion here was verified empirically against the
actual replay-mode output (not hand-predicted) -- see PROGRESS.md's Phase 9
entry for the two real findings this process surfaced: (1) the golden KB's
Jaipur attraction supply is thin enough that adding new competing rows
starves the Experiences Agent's free-slot-dependent ethics/royal-experience
insertion for OTHER personas (fixed by tagging existing rows instead of
adding new competing ones); (2) `PartyProfile.dietary` is AND-semantics (one
venue must satisfy every listed tag at once), not "different party members
have different needs" -- a `[jain, non_veg]` list silently zeroed every meal
for the Jain+laal-maas persona until corrected to `[jain]` alone.
"""


import pytest
from sqlalchemy import text

from app.agents.itinerary import age_gate_ok, youngest_child_age
from app.models.kb import EntityEnvelope
from evals.golden_trips.personas import GOLDEN_PERSONAS
from tests.test_p4_golden_trips import _run_persona


@pytest.mark.phase9
@pytest.mark.asyncio
@pytest.mark.ec("EC-J-12")
async def test_p9_photography_persona_gets_golden_hour_activities(golden_kb, async_session_maker):
    """Photography/culture enthusiast (problem-statement §4): shoot-timing
    matters -- at least some of the schedule is drawn from golden-hour-
    tagged sites (`photo_golden_hour` in the golden KB), not scheduled
    blind to light."""
    bb = await _run_persona("photography_culture", golden_kb, async_session_maker)
    golden_hour_count = sum(
        1 for day in bb.itinerary_working for a in day["activities"] if a.get("golden_hour") and not a["is_free_block"]
    )
    assert golden_hour_count >= 1, "photography persona: zero golden-hour activities scheduled"


@pytest.mark.phase9
@pytest.mark.asyncio
@pytest.mark.ec("EC-J-02")
async def test_p9_backpacker_solo_female_gets_hostel_tier_stays(golden_kb, async_session_maker):
    """Backpacker/solo traveller (problem-statement §4): budget-tight,
    hostel-tier stays, not just the safety/vetted-neighbourhood note already
    proven by test_p5_golden_trip_solo_female_persona_gets_vetted_stay_and_safety_notes."""
    bb = await _run_persona("backpacker_solo_female", golden_kb, async_session_maker)
    assert bb.draft_plan.stays, "backpacker persona: no stays in the plan"
    assert any("hostel" in s.primary_stay.lower() for s in bb.draft_plan.stays), (
        f"backpacker persona: no hostel-tier stay picked; got {[s.primary_stay for s in bb.draft_plan.stays]}"
    )


@pytest.mark.phase9
@pytest.mark.asyncio
@pytest.mark.ec("EC-J-09")
@pytest.mark.inv("INV-2")
async def test_p9_repeat_visitor_offbeat_weighting_proof(golden_kb, async_session_maker):
    """Repeat visitor (phase-9 §4.1): iconic_offbeat_dial>=7 must yield
    >=40% non-classic-circuit ("offbeat"-tagged, app/dal/scoring.py's own
    structural tag) activities -- proven two ways: an absolute floor on the
    actual persona's real end-to-end plan, AND a direct scoring-function
    check (below) that the dial mechanism itself has real, correctly-
    signed causal effect, isolated from interest-tag confounding."""
    bb = await _run_persona("repeat_visitor_offbeat", golden_kb, async_session_maker)

    offbeat_ids = {
        r[0]
        for r in (await golden_kb.execute(text("SELECT entity_id FROM taste_tags WHERE tag = 'offbeat'"))).all()
    }
    assert offbeat_ids, "no offbeat-tagged entities in the golden KB -- fixture regressed"

    def _offbeat_fraction(working_state: list[dict]) -> float:
        real = [a for day in working_state for a in day["activities"] if not a["is_free_block"]]
        if not real:
            return 0.0
        return sum(1 for a in real if a["entity_id"] in offbeat_ids) / len(real)

    fraction = _offbeat_fraction(bb.itinerary_working)
    assert fraction >= 0.40, f"repeat-visitor persona: only {fraction:.1%} offbeat activities, need >=40%"

    # Isolate the DIAL's own causal effect at the scoring-function level
    # (same precedent as EV-P1-05: "twin entities: offbeat dial 0->10 flips
    # their ranking"), rather than through the full pack_days pipeline --
    # tried that first, but with matched-weight entities the dial's
    # multiplier (app/dal/scoring.py's own 1 + |dial-5|*0.2, capped at a
    # small structural-tag weight of 1-3 in this KB) is real but too small
    # to flip which items make an already-supply-constrained day's cut,
    # confounded by every entity's OTHER, larger interest-tag scores. The
    # dial's mechanism itself, isolated, does flip ranking -- this is what
    # actually combines with real interest-weight matching (repeat_visitor's
    # own rural_life/stepwells/crafts weights, asserted above) to produce
    # the required real-world >=40% outcome.
    from app.dal.scoring import Dials, taste_score

    iconic_twin = {"iconic": 5.0}
    offbeat_twin = {"offbeat": 5.0}
    taste_vector: dict[str, float] = {}  # neither tag stated as an interest

    offbeat_leaning = Dials(iconic_offbeat=9.0)
    iconic_leaning = Dials(iconic_offbeat=1.0)
    assert taste_score(offbeat_twin, taste_vector, offbeat_leaning) > taste_score(iconic_twin, taste_vector, offbeat_leaning), (
        "offbeat dial (9) should rank the offbeat twin above the iconic twin"
    )
    assert taste_score(iconic_twin, taste_vector, iconic_leaning) > taste_score(offbeat_twin, taste_vector, iconic_leaning), (
        "iconic dial (1) should rank the iconic twin above the offbeat twin"
    )


@pytest.mark.phase9
@pytest.mark.ec("EC-J-14")
def test_p9_toddlers_family_age_gate_pure_function():
    """Toddlers family (phase-9 §4.1): `youngest_child_age` correctly reads
    "1 toddler (2), 1 child (6)" as youngest=2, and `age_gate_ok` excludes an
    entity carrying a `min_age` above that -- both pure functions, unit-
    tested directly (same pattern EC-C-01/EC-C-05 use for
    itinerary.pack_days) rather than depending on the golden KB fixture
    happening to route this persona through a min_age-tagged attraction."""
    group_composition = GOLDEN_PERSONAS["toddlers_family"].party.group_composition.value
    youngest = youngest_child_age(group_composition)
    assert youngest == 2, f"expected youngest=2 from {group_composition!r}, got {youngest}"

    no_restriction = EntityEnvelope(id="e1", name="Open Attraction", extra={})
    adult_only = EntityEnvelope(id="e2", name="Adventure Zipline", extra={"min_age": 10})
    toddler_ok = EntityEnvelope(id="e3", name="Toddler-Friendly Garden", extra={"min_age": 0})

    assert age_gate_ok(no_restriction, youngest) is True
    assert age_gate_ok(adult_only, youngest) is False
    assert age_gate_ok(toddler_ok, youngest) is True
    # Adults-only party (no child keyword) never gets an invented restriction.
    assert youngest_child_age("2 adults") is None
    assert age_gate_ok(adult_only, None) is True


@pytest.mark.phase9
@pytest.mark.asyncio
@pytest.mark.ec("EC-A-13")
@pytest.mark.inv("INV-2")
async def test_p9_wheelchair_user_zero_inaccessible_sites(golden_kb, async_session_maker):
    """Dedicated wheelchair-user persona (distinct from multigen_family's
    "avoid stairs" free-text mobility note): explicit "wheelchair user"
    phrasing must route through the same accessibility hard filter."""
    bb = await _run_persona("wheelchair_user", golden_kb, async_session_maker)
    assert bb.hard_constraints["accessibility_required"] is True

    inaccessible_names = {"Jagdish Temple", "Monsoon Palace", "Mehrangarh Fort", "Jaisalmer Fort", "Patwon ki Haveli"}
    for day in bb.draft_plan.days:
        for act in day.activities:
            assert act.name not in inaccessible_names, f"wheelchair persona: inaccessible site {act.name!r} scheduled"


@pytest.mark.phase9
@pytest.mark.asyncio
@pytest.mark.ec("EC-A-14")
@pytest.mark.inv("INV-2")
async def test_p9_jain_laalmaas_couple_group_meals_100pct_jain(golden_kb, async_session_maker):
    """Jain+laal-maas couple (EC-A-14): the party's shared dietary
    constraint is strict Jain (see the persona's own docstring for why
    `dietary` isn't `[jain, non_veg]` -- that's AND-semantics and silently
    zeroed every meal when first modeled that way, a real bug this test
    guards against regressing). Every scheduled GROUP meal must be
    Jain-confirmed; separately, the KB must genuinely carry a laal-maas
    option in the same city so the other partner's occasional departure is
    a real, bookable choice, not a fabricated one (INV-1)."""
    bb = await _run_persona("jain_laalmaas_couple", golden_kb, async_session_maker)
    meals = [m for day in bb.draft_plan.days for m in day.meals]
    assert meals, "jain+laal-maas persona: zero meals scheduled"
    for meal in meals:
        assert meal.dietary_confirmed, f"{meal.restaurant_name} not dietary-confirmed for the Jain persona"

    laalmaas_rows = (
        await golden_kb.execute(
            text("SELECT name FROM restaurants WHERE city_id = 'jaipur' AND description ILIKE '%laal maas%'")
        )
    ).all()
    assert laalmaas_rows, "no laal-maas-serving restaurant found in Jaipur -- KB regressed"


@pytest.mark.phase9
@pytest.mark.asyncio
@pytest.mark.ec("EC-C-12")
async def test_p9_senior_packed_pace_fatigue_is_tracked(golden_kb, async_session_maker):
    """Senior travellers on a deliberately packed pace (EC-C-12): the
    fatigue mechanism must actually engage (non-trivial fatigue_score on the
    early days, before the golden KB's small single-city attraction supply
    runs out -- the SAME exhaustion pattern the pre-existing luxury persona
    already exhibits from day 5 on a 7-day single-city trip, confirmed not
    specific to this persona). A dedicated senior fatigue *cap* distinct
    from the general pace/duration fatigue formula doesn't exist in
    app/agents/itinerary.py as of this phase -- this test proves what the
    mechanism actually does, not an aspirational stronger guarantee."""
    bb = await _run_persona("senior_packed", golden_kb, async_session_maker)
    assert bb.profile_frozen.taste.pace.value == "packed"
    fatigue_scores = [d["fatigue_score"] for d in bb.itinerary_working]
    assert fatigue_scores, "senior persona: no working-day fatigue data at all"
    assert any(f > 0 for f in fatigue_scores), "senior persona: fatigue never tracked above zero on any day"

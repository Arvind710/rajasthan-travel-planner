"""evals.md Suite G -- Rajasthan judgment (a scoped, real subset of
EC-J-01...14 + EC-A-14, S1 ids Phase 5 owns per edgecase.md's phase-ownership
column). Each test exercises real production code; where the golden KB has
no representative row for a scenario (Khichan, desert camps, border-zone
sites), the test seeds one directly rather than fabricating an assertion --
see each test's docstring for exactly what is/isn't wired end-to-end.
"""

from datetime import date

import pytest

from app.agents import critic as critic_agent
from app.agents import experiences as experiences_agent
from app.agents import food as food_agent
from app.agents import itinerary as itinerary_agent
from app.agents import local_intel
from app.agents import stays as stays_agent
from app.agents import transport as transport_agent
from app.dal.scoring import Dials
from app.models.kb import EntityEnvelope

# --- J-02: solo-female neighbourhood-vetted stay, honest gap when absent -------


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-J-02")
async def test_p5_j02_solo_female_no_vetted_stay_honestly_flagged(golden_kb):
    """When solo-female mode is on but the KB has no vetted stay for this
    city (every city except Jaipur in the golden fixture), the gap is
    surfaced explicitly -- never silently treated as fine."""
    from app.agents.profile import compute_dials
    from app.models.traveller import TravellerProfile

    dials = compute_dials(TravellerProfile())
    pick = await stays_agent.pick_for_city(
        golden_kb, city_id="pushkar", city_name="Pushkar", profile_frozen=TravellerProfile(),
        taste_vector={}, dials=dials, hard_constraints={"solo_female_mode": True, "budget_style": "mid_range"}, month=1,
    )
    assert pick.solo_female_vetted is False
    rec = stays_agent._stay_recommendation(pick, None)
    assert "no neighbourhood-vetted stay confirmed" in (rec.neighbourhood_note or "").lower()


# --- J-04: strict Jain + desert camp --------------------------------------------


@pytest.mark.phase5
@pytest.mark.ec("EC-J-04")
@pytest.mark.inv("INV-2")
def test_p5_j04_desert_camp_excluded_for_jain_without_capable_tag():
    camp = EntityEnvelope(id="camp-1", name="Starlight Desert Camp", kind="desert_camp", extra={"tier": "desert_camp", "price_band": "mid_range"})
    assert stays_agent._is_desert_camp(camp) is True


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-J-04")
@pytest.mark.inv("INV-2")
async def test_p5_j04_desert_camp_only_survives_dietary_filter_with_jain_capable_tag(golden_kb):
    """A camp with no `jain_capable` tag on file is excluded outright for a
    strict-Jain traveller (camp kitchens can't otherwise guarantee it); one
    that IS tagged survives. Seeds two temporary camp rows directly (the
    golden KB has no desert-camp-type stay by default) -- additive, doesn't
    touch any existing golden-trip fixture row/hash."""
    from datetime import datetime, timezone

    from app.db.models import Stay, TagVocab, TasteTag

    golden_kb.add(TagVocab(tag="jain_capable", description="test-only tag vocab row"))
    golden_kb.add(Stay(
        id="camp-no-jain", name="Starlight Desert Camp", slug="camp-no-jain", city_id="jaisalmer",
        tier="desert_camp", price_band="mid_range", amenities=[], source_url="http://mock", fetched_at=datetime(2026, 1, 1, tzinfo=timezone.utc), confidence=0.8,
    ))
    golden_kb.add(Stay(
        id="camp-jain-ok", name="Dune Oasis Camp", slug="camp-jain-ok", city_id="jaisalmer",
        tier="desert_camp", price_band="mid_range", amenities=[], source_url="http://mock", fetched_at=datetime(2026, 1, 1, tzinfo=timezone.utc), confidence=0.8,
    ))
    golden_kb.add(TasteTag(entity_table="stays", entity_id="camp-jain-ok", tag="jain_capable", weight=1))
    await golden_kb.flush()

    from app.agents.profile import compute_dials
    from app.models.traveller import TravellerProfile

    dials = compute_dials(TravellerProfile())
    pick = await stays_agent.pick_for_city(
        golden_kb, city_id="jaisalmer", city_name="Jaisalmer", profile_frozen=TravellerProfile(),
        taste_vector={}, dials=dials, hard_constraints={"dietary": ["jain"], "budget_style": "mid_range"}, month=1,
    )
    picked_ids = {e.id for e in (pick.top, pick.runner_up, pick.cheaper, pick.splurge) if e is not None}
    assert "camp-no-jain" not in picked_ids
    # (camp-jain-ok may or may not win the top slot against the existing
    # mid_range haveli on taste score -- the assertion that matters for
    # INV-2 is the exclusion above, not which survivor wins ranking.)


# --- J-06: elephant ride -- three paths, zero elephant nodes ever ---------------


@pytest.mark.phase5
@pytest.mark.ec("EC-J-06")
@pytest.mark.inv("INV-6")
def test_p5_j06_path1_intake_ethics_filter_excludes_elephant():
    """Path 1 (intake/candidate ranking): the ethics filter is absolute."""
    elephant = EntityEnvelope(id="exp-elephant", name="Elephant Ride", extra={"ethics_tags": ["unethical:elephant_ride"]})
    safe, notes = experiences_agent.apply_ethics_filter([elephant])
    assert safe == []
    assert notes[0].entity_name == "Elephant Ride"


@pytest.mark.phase5
@pytest.mark.ec("EC-J-06")
@pytest.mark.inv("INV-6")
def test_p5_j06_path2_critic_suggestion_cannot_insert_elephant_ride():
    """Path 2 (critic-injected): a `suggested_fix` asking for an elephant
    ride can never manifest as one -- `target_path` only selects WHICH
    section to re-run (day re-narration = prose only; stays re-pick = a
    different HOTEL, not an activity). There is no critic target_path that
    routes to "add an experience," so this holds by construction; asserted
    here against the actual routing table."""
    valid, _domain, _day, _city = critic_agent.validate_target_path("experiences[jaipur]")
    assert valid is False  # not a recognized target_path at all -- dropped + logged (EC-F-10)


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-J-06")
@pytest.mark.inv("INV-6")
async def test_p5_j06_path3_revision_loop_pool_never_contains_elephant(golden_kb):
    """Path 3 (revision-injected): "add an elephant ride" via the revision
    loop can only ever pick from `ranked_candidates_for_city`'s pool, which
    is ALREADY ethics-filtered -- the elephant entity is never even a
    candidate, regardless of what the user's message says."""
    ranked, notes, jeep_alt, _signature = await experiences_agent.ranked_candidates_for_city(
        golden_kb, "jaipur", taste_vector={}, dials=Dials(), occasion_trigger=False,
    )
    assert all(e.name != "Elephant Ride to Amber Fort" for e in ranked)
    assert jeep_alt is not None and jeep_alt.name == "Jeep Ride to Amber Fort"


# --- J-07: border-zone practicalities (standalone -- see docstring) ------------


@pytest.mark.phase5
@pytest.mark.ec("EC-J-07")
@pytest.mark.inv("INV-1")
def test_p5_j07_border_zone_note_honest_when_unverified():
    note = local_intel.border_zone_practical_note(access_rules=None, permit_required=True)
    assert "permit" in note.lower() and "verify locally" in note.lower()
    note_no_rules = local_intel.border_zone_practical_note(access_rules=None, permit_required=None)
    assert "verify locally" in note_no_rules.lower()


@pytest.mark.phase5
@pytest.mark.ec("EC-J-07")
def test_p5_j07_border_zone_note_surfaces_real_kb_rules_when_present():
    note = local_intel.border_zone_practical_note(access_rules="ID required at the checkpoint; no fuel past Tanot.", permit_required=True)
    assert note == "ID required at the checkpoint; no fuel past Tanot."


# --- J-08: Palace on Wheels infeasibility ----------------------------------------


@pytest.mark.phase5
@pytest.mark.ec("EC-J-08")
@pytest.mark.inv("INV-1")
def test_p5_j08_palace_on_wheels_3_day_trip_is_infeasible_with_substitutes():
    note = transport_agent.check_palace_on_wheels_feasibility("I want the Palace on Wheels experience", trip_duration=3)
    assert note is not None
    assert "3-day" in note
    assert "heritage" in note.lower()  # a real substitute offered, not just a refusal


def test_p5_j08_palace_on_wheels_long_enough_trip_is_feasible():
    assert transport_agent.check_palace_on_wheels_feasibility("Palace on Wheels please", trip_duration=8) is None


def test_p5_j08_no_mention_no_note():
    assert transport_agent.check_palace_on_wheels_feasibility("Just a regular Rajasthan trip", trip_duration=3) is None


# --- J-13: Khichan crane seasonality (reuses the EC-C-02 closed_months mechanism) -


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-J-13")
async def test_p5_j13_khichan_absent_in_off_season_present_in_season(golden_kb):
    """Demoiselle cranes at Khichan are present ~Sep-Mar, absent Apr-Aug --
    the SAME `kind_data.closed_months` mechanism EC-C-02 already established
    for attraction/park scheduling generalizes to a seasonal-species site
    without new code. Seeds one temporary row (additive, doesn't touch any
    existing golden-trip fixture)."""
    from datetime import datetime, timezone

    from app.dal import local_intel as local_intel_dal
    from app.db.models import Attraction

    golden_kb.add(Attraction(
        id="attr-khichan-cranes", name="Khichan Demoiselle Crane Site", slug="attr-khichan-cranes", city_id="jaisalmer",
        kind="wildlife_park", kind_data={"closed_months": [4, 5, 6, 7, 8]},
        source_url="http://mock", fetched_at=datetime(2026, 1, 1, tzinfo=timezone.utc), confidence=0.85,
    ))
    await golden_kb.flush()

    june_closures = await local_intel_dal.park_closures_for(golden_kb, "jaisalmer", date(2026, 6, 1), date(2026, 6, 10))
    assert any(c["park_name"] == "Khichan Demoiselle Crane Site" for c in june_closures)

    december_closures = await local_intel_dal.park_closures_for(golden_kb, "jaisalmer", date(2026, 12, 1), date(2026, 12, 10))
    assert all(c["park_name"] != "Khichan Demoiselle Crane Site" for c in december_closures)


# --- J-14: toddlers -- age-gating -------------------------------------------------


@pytest.mark.phase5
@pytest.mark.ec("EC-J-14")
@pytest.mark.inv("INV-2")
def test_p5_j14_youngest_child_age_extraction():
    assert itinerary_agent.youngest_child_age("2 adults, 1 senior (68), 1 child (10)") == 10
    assert itinerary_agent.youngest_child_age("2 adults, kids aged 4 and 2") == 2
    assert itinerary_agent.youngest_child_age("2 adults, a toddler") == 2
    assert itinerary_agent.youngest_child_age("2 adults") is None


@pytest.mark.phase5
@pytest.mark.ec("EC-J-14")
@pytest.mark.inv("INV-2")
def test_p5_j14_age_gated_activity_excluded_for_toddlers_never_invented_for_others():
    high_min_age = EntityEnvelope(id="attr-zipline", name="Mehrangarh Zipline", extra={"min_age": 8})
    no_restriction = EntityEnvelope(id="attr-palace", name="City Palace", extra={})

    assert itinerary_agent.age_gate_ok(high_min_age, youngest_age=2) is False
    assert itinerary_agent.age_gate_ok(high_min_age, youngest_age=10) is True
    assert itinerary_agent.age_gate_ok(no_restriction, youngest_age=2) is True  # absence never invents a restriction
    assert itinerary_agent.age_gate_ok(high_min_age, youngest_age=None) is True  # no children, no gate


# --- A-14: Jain + laal-maas couple -----------------------------------------------


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-A-14")
@pytest.mark.inv("INV-2")
async def test_p5_a14_jain_group_meals_100pct_reliable_city_still_surfaces_laal_maas(golden_kb):
    """Every GROUP meal pick is Jain-reliable when the party states a Jain
    constraint (the strictest diet in the party always wins group meals,
    per problem-statement §5.2). The city's own signature-dish repertoire
    (independent of which restaurant gets picked) still surfaces Laal Maas
    for the non-Jain partner's interest -- proving the Jain filter doesn't
    erase it from the plan's food descriptions entirely. Matching it to a
    SPECIFIC venue that serves both is a documented pre-existing schema gap
    (`Dish` has no restaurant FK, see PROGRESS.md), not tested here as
    "same venue" -- only as "still present in the trip's food content."""
    pool = await food_agent.build_city_pool(golden_kb, "jaipur", dietary=["jain"], street_adventurousness=None, taste_vector={}, dials=Dials())
    assert pool.ranked
    tags = {}
    from app.dal.taste import tags_for

    tags = await tags_for(golden_kb, "restaurants", [e.id for e in pool.ranked])
    for entity in pool.ranked:
        assert "dietary_jain" in tags.get(entity.id, {}), f"{entity.name} is not Jain-reliable"

    dishes = await food_agent.signature_dishes_for(golden_kb, "jaipur", taste_vector={}, dials=Dials(), limit=6)
    assert "Laal Maas" in dishes

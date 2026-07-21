"""Phase 5 §6 acceptance (tasks 4.1-4.5 only -- budget/critic/verify/revision
loop/golden-trip extension are out of scope this session, per
phase-5-full-agent-roster.md). Targeted at the highest-risk pure logic in
each new agent: dietary/ethics hard filters (a violation is a bug, never a
preference miss -- INV-2), the protected-vs-fillable free-slot distinction,
splurge-night selection, and Local Intelligence's festival/climate/seasonal
logic. Full end-to-end exercise of all 5 agents together already happens via
the golden-trip suite (tests/test_p4_golden_trips.py), which now runs real
stays/transport/food/experiences/local_intel, not stubs.
"""

from datetime import date

import pytest

from app.agents import experiences as experiences_agent
from app.agents import food as food_agent
from app.agents import local_intel
from app.agents import stays as stays_agent
from app.dal import stays as stays_dal
from app.dal.scoring import Dials
from app.models.kb import EntityEnvelope
from app.models.traveller import (
    AccommodationPrefs,
    PartyProfile,
    Provenance,
    Slot,
    TravellerProfile,
)


def _explicit(value):
    return Slot(value=value, status=Provenance.explicit)


# --- Accommodation Agent (§4.1) ----------------------------------------------


@pytest.mark.phase5
@pytest.mark.asyncio
async def test_p5_stays_accessibility_filter_never_relaxed(golden_kb):
    """§4.1: accessibility (lift/ground-floor) is a hard constraint -- unlike
    price band, it must never be silently dropped even if it would otherwise
    empty the candidate pool (INV-2)."""
    candidates = await stays_dal.search(golden_kb, "jaipur", must_have_amenities=["lift"])
    assert candidates, "golden KB seeds a lift-equipped Jaipur stay"
    assert all("lift" in (c.extra or {}).get("amenities", []) for c in candidates)

    # A nonsense amenity that no stay has: the hard filter correctly returns
    # nothing rather than inventing a match.
    none_found = await stays_dal.search(golden_kb, "jaipur", must_have_amenities=["helipad"])
    assert none_found == []


@pytest.mark.phase5
@pytest.mark.asyncio
async def test_p5_stays_pool_required_for_heat_month_trip(golden_kb):
    """§4.1: pool becomes a must-have amenity for Mar-Jun trips."""
    profile = TravellerProfile(party=PartyProfile(), accommodation=AccommodationPrefs())
    amenities = stays_agent._must_have_amenities(profile, month=5, accessibility_required=False)
    assert "pool" in amenities
    amenities_cold = stays_agent._must_have_amenities(profile, month=12, accessibility_required=False)
    assert "pool" not in amenities_cold


def test_p5_stays_splurge_night_only_when_flagged_or_mixed_budget():
    pick_with_splurge = stays_agent.CityStayPick(
        city_id="udaipur", city_name="Udaipur",
        splurge=EntityEnvelope(id="stay-udaipur-splurge", name="Island Palace Udaipur"),
        score_deltas={"top_score": 0.5},
    )
    # Neither flagged nor mixed budget -> no proposal at all.
    assert stays_agent.select_splurge_night([pick_with_splurge], flagged=False, budget_style="mid_range") is None
    # Flagged explicitly -> proposes the splurge alternative.
    proposal = stays_agent.select_splurge_night([pick_with_splurge], flagged=True, budget_style="mid_range")
    assert proposal is not None
    assert proposal.stay.name == "Island Palace Udaipur"
    # Mixed budget style alone (no explicit flag) also triggers it.
    proposal2 = stays_agent.select_splurge_night([pick_with_splurge], flagged=False, budget_style="mixed")
    assert proposal2 is not None


# --- Food & Dining Agent (§4.3) ----------------------------------------------


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("dietary-hard-filter")
@pytest.mark.inv("INV-2")
async def test_p5_food_jain_filter_excludes_non_confirmed_restaurants(golden_kb):
    """A dietary violation is a bug, never a preference miss: only
    restaurants carrying the explicit `dietary_jain` reliability tag survive
    -- a restaurant with zero tag data is excluded, not assumed safe."""
    pool = await food_agent.build_city_pool(
        golden_kb, "jaipur", dietary=["jain"], street_adventurousness=None,
        taste_vector={}, dials=Dials(),
    )
    assert pool.ranked, "golden KB seeds a Jain-reliable Jaipur restaurant"
    names = {e.name for e in pool.ranked}
    assert "Laxmi Misthan Bhandar" in names  # tagged dietary_jain in the fixture
    assert "Handi Restaurant" not in names  # non-veg only, no dietary_jain tag


@pytest.mark.phase5
@pytest.mark.asyncio
async def test_p5_food_street_adventurousness_gates_street_stalls(golden_kb):
    low = await food_agent.build_city_pool(
        golden_kb, "jaipur", dietary=[], street_adventurousness=1, taste_vector={}, dials=Dials(),
    )
    names_low = {e.name for e in low.ranked}
    assert "Street Chaat Corner" not in names_low  # a street_stall-tagged restaurant

    high = await food_agent.build_city_pool(
        golden_kb, "jaipur", dietary=[], street_adventurousness=5, taste_vector={}, dials=Dials(),
    )
    names_high = {e.name for e in high.ranked}
    assert "Street Chaat Corner" in names_high


@pytest.mark.phase5
@pytest.mark.asyncio
async def test_p5_food_legendary_institution_guaranteed_day_one_lunch(golden_kb):
    pool = await food_agent.build_city_pool(
        golden_kb, "jaipur", dietary=[], street_adventurousness=3, taste_vector={}, dials=Dials(),
    )
    assert pool.legendary is not None
    assert pool.legendary.name == "Laxmi Misthan Bhandar"
    per_day = food_agent._assign_meals_for_city(pool, num_days=2, signature_dishes=[], street_adventurousness=3, dietary_active=False)
    day1_lunch = next(p for p in per_day[0] if p.meal_slot == "lunch")
    assert day1_lunch.is_legendary_institution
    assert day1_lunch.restaurant_name == "Laxmi Misthan Bhandar"


# --- Experiences Agent (§4.4) -------------------------------------------------


def test_p5_experiences_ethics_filter_excludes_elephant_ride_and_uncertified_operator():
    elephant = EntityEnvelope(id="exp-elephant", name="Elephant Ride", extra={"ethics_tags": ["unethical:elephant_ride"]})
    jeep = EntityEnvelope(id="exp-jeep", name="Jeep Ride", extra={"ethics_tags": ["jeep_alternative"]})
    camel_bad = EntityEnvelope(id="exp-camel-bad", name="Budget Camel Safari", extra={"ethics_tags": ["animal_operator"]})
    camel_good = EntityEnvelope(
        id="exp-camel-good", name="Certified Camel Safari",
        extra={"ethics_tags": ["animal_operator", "welfare_certified"]},
    )
    fine = EntityEnvelope(id="exp-fine", name="Block Printing", extra={"ethics_tags": []})

    safe, notes = experiences_agent.apply_ethics_filter([elephant, jeep, camel_bad, camel_good, fine])
    safe_ids = {e.id for e in safe}
    assert safe_ids == {"exp-jeep", "exp-camel-good", "exp-fine"}
    excluded_ids = {n.entity_name for n in notes}
    assert excluded_ids == {"Elephant Ride", "Budget Camel Safari"}


@pytest.mark.phase5
@pytest.mark.asyncio
async def test_p5_experiences_jeep_substitute_surfaces_for_jaipur(golden_kb):
    ranked, notes, jeep_alt, signature = await experiences_agent.ranked_candidates_for_city(
        golden_kb, "jaipur", taste_vector={}, dials=Dials(), occasion_trigger=False,
    )
    assert any("elephant" in n.reason for n in notes)
    assert jeep_alt is not None
    assert jeep_alt.name == "Jeep Ride to Amber Fort"
    assert ranked[0].id == jeep_alt.id  # boosted to the front
    assert jeep_alt.id in {s.id for s in signature}  # guaranteed a slot


def test_p5_experiences_never_fills_protected_slots():
    itinerary_working = [
        {
            "day_number": 1, "city_id": "udaipur", "city_name": "Udaipur", "date": "2026-11-20",
            "activities": [
                {"time_block": "morning", "start_time": "08:00", "is_free_block": False, "protected": False, "name": "City Palace"},
                {"time_block": "afternoon", "start_time": "14:00", "is_free_block": True, "protected": True, "name": "Free time"},
                {"time_block": "evening", "start_time": "17:30", "is_free_block": True, "protected": False, "name": "Free time"},
            ],
        }
    ]
    slots = experiences_agent.find_fillable_slots(itinerary_working)
    # Only the non-protected free block is fillable.
    assert len(slots) == 1
    assert slots[0].time_block_combined == "evening 17:30"

    itinerary_days = [
        {
            "day_number": 1,
            "activities": [
                {"time_block": "morning 08:00", "name": "City Palace", "is_free_block": False, "protected": False, "kb_ids": ["attr-1"]},
                {"time_block": "afternoon 14:00", "name": "Free time", "is_free_block": True, "protected": True, "kb_ids": []},
                {"time_block": "evening 17:30", "name": "Free time", "is_free_block": True, "protected": False, "kb_ids": []},
            ],
        }
    ]
    pick = EntityEnvelope(id="exp-1", name="Private Lakeside Dinner")
    updated = experiences_agent.fill_free_slots(
        itinerary_days, slots, {(1, "evening 17:30"): pick}, {},
    )
    acts = {a["time_block"]: a for a in updated[0]["activities"]}
    assert acts["afternoon 14:00"]["name"] == "Free time"  # protected block untouched
    assert acts["evening 17:30"]["name"] == "Private Lakeside Dinner"
    assert acts["evening 17:30"]["is_free_block"] is False


# --- Local Intelligence Agent (§4.5) -----------------------------------------


@pytest.mark.phase5
@pytest.mark.asyncio
async def test_p5_local_intel_festival_opportunity_vs_conflict(golden_kb):
    start, end = date(2026, 11, 20), date(2026, 11, 26)
    opportunity = await local_intel.festival_alignment(golden_kb, "pushkar", "Pushkar", start, end, crowd_tolerance=8)
    assert opportunity is not None
    assert opportunity["kind"] == "opportunity"
    assert "Pushkar Camel Fair" in opportunity["events"]

    conflict = await local_intel.festival_alignment(golden_kb, "pushkar", "Pushkar", start, end, crowd_tolerance=2)
    assert conflict is not None
    assert conflict["kind"] == "conflict"

    no_overlap = await local_intel.festival_alignment(golden_kb, "pushkar", "Pushkar", date(2026, 3, 1), date(2026, 3, 5), crowd_tolerance=8)
    assert no_overlap is None


def test_p5_local_intel_climate_advisory_flags_heat_monsoon_fog():
    assert "heat" in local_intel.climate_advisory("Jaisalmer", 5, None)
    assert "monsoon" in local_intel.climate_advisory("Jaisalmer", 8, None)
    assert "fog" in local_intel.climate_advisory("Jaisalmer", 12, None)
    assert local_intel.climate_advisory("Jaisalmer", 10, None) is None


def test_p5_local_intel_reinforces_seasonal_warning_only_for_desert_plus_heat():
    warning = local_intel.reinforce_seasonal_warning(["Jaisalmer", "Jodhpur"], date(2026, 5, 10))
    assert warning is not None
    assert "Jaisalmer" in warning

    no_desert = local_intel.reinforce_seasonal_warning(["Udaipur", "Jaipur"], date(2026, 5, 10))
    assert no_desert is None

    no_heat_month = local_intel.reinforce_seasonal_warning(["Jaisalmer"], date(2026, 12, 10))
    assert no_heat_month is None


@pytest.mark.phase5
@pytest.mark.asyncio
async def test_p5_local_intel_park_closure_detected_within_window(golden_kb):
    closures = await local_intel.local_intel_dal.park_closures_for(golden_kb, "jaisalmer", date(2026, 7, 1), date(2026, 8, 15))
    assert closures
    assert closures[0]["park_name"] == "Desert National Park"
    assert 7 in closures[0]["closed_months"]

    no_closures = await local_intel.local_intel_dal.park_closures_for(golden_kb, "jaisalmer", date(2026, 1, 1), date(2026, 1, 31))
    assert no_closures == []

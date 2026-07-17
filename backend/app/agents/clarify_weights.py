"""Clarification Agent sensitivity table (Phase 4 §4.2).

Static data, not logic: one row per Section-5 slot the user could conceivably
answer a question about (system-gathered §5.7 "contextual" slots are excluded
-- those are computed/looked-up, never asked). `weight` is plan-sensitivity
(1-10, higher = answering it changes the plan more); `impacts` names the
downstream decision(s) it feeds, used by clarify.py to justify why a slot
was (or wasn't) worth a question. Every row is commented with its rationale
so the ranking is auditable, not vibes.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class SlotSensitivity:
    weight: int  # 1-10, plan-sensitivity
    impacts: tuple[str, ...]
    quick_options: tuple[str, ...] = ()  # enum-backed slots only; () = free text


SLOT_SENSITIVITY: dict[str, SlotSensitivity] = {
    # --- §5.1 Trip Fundamentals ---------------------------------------------
    # Dates gate everything: season, festival alignment, heat/monsoon rules,
    # which parks are even open. Nothing downstream is stable without it.
    "fundamentals.travel_dates": SlotSensitivity(10, ("routing", "itinerary_seasonality", "hard_constraint")),
    "fundamentals.trip_duration": SlotSensitivity(10, ("routing", "circuit_depth")),
    "fundamentals.date_flexibility": SlotSensitivity(4, ("festival_alignment",)),
    # Origin decides entry airport/city and jet-lag buffer -- material but
    # rarely plan-breaking, so mid-weight.
    "fundamentals.origin": SlotSensitivity(6, ("routing", "arrival_buffer")),
    "fundamentals.entry_exit_prefs": SlotSensitivity(4, ("routing",)),
    "fundamentals.onward_travel": SlotSensitivity(3, ("routing",)),
    # --- §5.2 Traveller Composition & Constraints ---------------------------
    "party.group_composition": SlotSensitivity(9, ("itinerary_activities", "stays", "hard_constraint")),
    # Mobility reshapes the entire sightseeing plan (forts w/ stairs); a hard
    # constraint, tied with dates for the top weight.
    "party.mobility": SlotSensitivity(9, ("itinerary_accessibility", "hard_constraint")),
    "party.health": SlotSensitivity(6, ("heat_protocol", "medical_proximity")),
    # Dietary is near-top: Jain/vegan reliability materially changes which
    # restaurants are even candidates.
    "party.dietary": SlotSensitivity(8, ("food", "hard_constraint")),
    "party.street_food_adventurousness": SlotSensitivity(3, ("food",)),
    "party.languages": SlotSensitivity(2, ("guide_selection",)),
    "party.nationality": SlotSensitivity(5, ("monument_pricing", "visa_notes")),
    "party.solo_female_mode": SlotSensitivity(7, ("stays", "transport", "safety")),
    "party.special_occasion": SlotSensitivity(5, ("experiences", "stays")),
    "party.prior_experience": SlotSensitivity(3, ("offbeat_weighting",)),
    # --- §5.3 Budget & Spend Philosophy -------------------------------------
    "budget.total_budget": SlotSensitivity(9, ("budget", "stays", "hard_constraint")),
    "budget.budget_style": SlotSensitivity(8, ("stays", "food", "experiences"),
                                            ("backpacker", "mid_range", "premium", "luxury", "mixed")),
    "budget.splurge_priorities": SlotSensitivity(4, ("budget_allocation",)),
    "budget.comfort_bands": SlotSensitivity(4, ("stays", "food")),
    "budget.payment_prefs": SlotSensitivity(2, ("booking_links",)),
    # --- §5.4 Interests, Taste & Style ---------------------------------------
    "taste.interest_weights": SlotSensitivity(7, ("routing", "itinerary_activities")),
    "taste.iconic_offbeat_dial": SlotSensitivity(5, ("routing", "itinerary_activities")),
    # Pace is the single biggest driver of itinerary density and city count
    # (problem statement §5.4) -- weighted with dates/duration-adjacent.
    "taste.pace": SlotSensitivity(7, ("itinerary_density", "circuit_depth"),
                                   ("relaxed", "balanced", "packed")),
    "taste.crowd_tolerance": SlotSensitivity(5, ("itinerary_timing",)),
    "taste.luxury_authenticity_dial": SlotSensitivity(5, ("stays", "experiences")),
    "taste.guided_independent": SlotSensitivity(3, ("experiences",)),
    "taste.morning_night": SlotSensitivity(3, ("itinerary_timing",)),
    "taste.shopping_interests": SlotSensitivity(2, ("itinerary_activities",)),
    "taste.photography_intent": SlotSensitivity(3, ("itinerary_golden_hour",)),
    "taste.ethical_prefs": SlotSensitivity(4, ("experiences", "hard_constraint")),
    "taste.nightlife_style": SlotSensitivity(2, ("itinerary_activities",)),
    "taste.wellness": SlotSensitivity(2, ("itinerary_activities",)),
    # --- §5.5 Accommodation Preferences -------------------------------------
    "accommodation.property_character": SlotSensitivity(
        5, ("stays",), ("haveli", "palace", "boutique", "chain", "hostel", "homestay", "desert_camp", "eco_lodge")
    ),
    "accommodation.star_band": SlotSensitivity(3, ("stays",)),
    "accommodation.must_have_amenities": SlotSensitivity(4, ("stays", "hard_constraint")),
    "accommodation.location_pref": SlotSensitivity(3, ("stays",)),
    "accommodation.one_splurge_night": SlotSensitivity(3, ("stays", "budget")),
    "accommodation.desert_camp_pref": SlotSensitivity(2, ("stays",)),
    # --- §5.6 Transport & Logistics Preferences -----------------------------
    "transport.intercity_mode": SlotSensitivity(4, ("routing", "transport")),
    # Drive-cap is a hard constraint on routing feasibility itself.
    "transport.max_drive_hours_per_day": SlotSensitivity(6, ("routing", "hard_constraint")),
    "transport.road_trip_appetite": SlotSensitivity(3, ("routing",)),
    "transport.intracity_pref": SlotSensitivity(2, ("itinerary_transfers",)),
    "transport.arrival_departure_buffers": SlotSensitivity(3, ("itinerary_arrival_day",)),
}

# Below this remaining total info-value, round 2 is skipped entirely (§4.2:
# "skip round 2 entirely if remaining information value < threshold").
ROUND2_INFO_VALUE_THRESHOLD = 5.0

# Confidence below this counts as "worth confirming" for an inferred slot.
INFERRED_CONFIDENCE_THRESHOLD = 0.6

ROUND1_MAX_QUESTIONS = 4
ROUND2_MAX_QUESTIONS = 3


def flat_slot_paths() -> tuple[str, ...]:
    return tuple(SLOT_SENSITIVITY.keys())


def get_by_path(path: str) -> SlotSensitivity | None:
    return SLOT_SENSITIVITY.get(path)


# §4.2's own worked example lists a specific priority order for the top
# slots ("travel_dates 10, trip_duration 10, budget_total 9, mobility 9,
# party_composition 9, dietary 8, pace 7, interests_top3 7, origin_city 6,
# occasion 5, stay_character 5"). Weight alone leaves ties (three slots at
# weight 9) to whatever order a dict happens to iterate in, which isn't
# guaranteed to match that intent -- §6 explicitly requires budget among a
# fully-vague input's round-1 top 4, so the tie-break has to be deterministic
# and match the spec's own ordering, not incidental dict order.
_TIE_BREAK_ORDER = (
    "fundamentals.travel_dates",
    "fundamentals.trip_duration",
    "budget.total_budget",
    "party.mobility",
    "party.group_composition",
    "party.dietary",
    "taste.pace",
    "taste.interest_weights",
    "fundamentals.origin",
    "party.special_occasion",
    "accommodation.property_character",
)


def tie_break_rank(path: str) -> int:
    """Lower = higher priority when info_value ties. A tension pseudo-slot
    (path "tension:<id>") always wins ties -- it already blocks scoring
    outright. Anything else not in the spec's worked example sorts after it,
    in a stable (dict-order) manner."""
    if path.startswith("tension:"):
        return -1
    try:
        return _TIE_BREAK_ORDER.index(path)
    except ValueError:
        return len(_TIE_BREAK_ORDER) + list(SLOT_SENSITIVITY.keys()).index(path)


__all__ = [
    "INFERRED_CONFIDENCE_THRESHOLD",
    "ROUND1_MAX_QUESTIONS",
    "ROUND2_MAX_QUESTIONS",
    "ROUND2_INFO_VALUE_THRESHOLD",
    "SLOT_SENSITIVITY",
    "SlotSensitivity",
    "flat_slot_paths",
    "get_by_path",
    "tie_break_rank",
]

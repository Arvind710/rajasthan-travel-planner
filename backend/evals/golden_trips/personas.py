"""Golden trips v0 (Phase 4 §4.8): three scripted personas from
problem-statement §4, fully-specified `TravellerProfile`s (fixed inputs).

These skip INTAKE/CLARIFY's LLM steps deliberately -- §4.8's own assertion
list (constraints satisfied, zero closed-day placements, drive caps
respected, hallucination gate clean, schema-valid JSON) is about the OUTPUT
PLAN given a profile, not about the conversational path to it. Clarification
question-selection is unit-tested directly and separately (deterministic
code, no LLM needed) against `app/agents/clarify.py`.
"""

from app.models.traveller import (
    AccommodationPrefs,
    BudgetProfile,
    BudgetStyle,
    DietaryProfile,
    Interest,
    PaceLevel,
    PartyProfile,
    Provenance,
    Slot,
    StayCharacter,
    TasteProfile,
    TransportPrefs,
    TravellerProfile,
    TripFundamentals,
)


def _explicit(value):
    return Slot(value=value, status=Provenance.explicit)


PERSONA_1_INTERNATIONAL_COUPLE = TravellerProfile(
    fundamentals=TripFundamentals(
        travel_dates=_explicit("20-29 November 2026"),
        trip_duration=_explicit(9),
        origin=_explicit("London"),
        entry_exit_prefs=_explicit("open-jaw is fine, fly out of a different city"),
    ),
    party=PartyProfile(
        group_composition=_explicit("2 adults"),
        mobility=_explicit("no mobility constraints"),
        dietary=_explicit([DietaryProfile.non_veg]),
        nationality=_explicit("British"),
        prior_experience=_explicit("first time in India"),
        special_occasion=_explicit("anniversary"),
    ),
    budget=BudgetProfile(
        total_budget=_explicit("Rs 1,50,000 for two, excluding flights"),
        budget_style=_explicit(BudgetStyle.mid_range),
        splurge_priorities=_explicit(["stays"]),
    ),
    taste=TasteProfile(
        interest_weights=_explicit({
            Interest.forts_palaces: 8, Interest.photography: 6, Interest.food: 6, Interest.crafts_textiles: 5,
        }),
        pace=_explicit(PaceLevel.balanced),
        crowd_tolerance=_explicit(5),
        iconic_offbeat_dial=_explicit(3),
    ),
    accommodation=AccommodationPrefs(
        property_character=_explicit([StayCharacter.boutique, StayCharacter.haveli]),
        one_splurge_night=_explicit(True),
    ),
    transport=TransportPrefs(max_drive_hours_per_day=_explicit(6)),
)

PERSONA_2_DOMESTIC_WEEKENDER = TravellerProfile(
    fundamentals=TripFundamentals(
        travel_dates=_explicit("15-17 February 2027"),
        trip_duration=_explicit(3),
        origin=_explicit("Delhi"),
        entry_exit_prefs=_explicit("round trip, returning to Delhi"),
    ),
    party=PartyProfile(
        group_composition=_explicit("4 friends"),
        mobility=_explicit("no mobility constraints"),
        dietary=_explicit([]),
        prior_experience=_explicit("been to India many times"),
    ),
    budget=BudgetProfile(budget_style=_explicit(BudgetStyle.mid_range)),
    taste=TasteProfile(
        interest_weights=_explicit({
            Interest.forts_palaces: 7, Interest.food: 7, Interest.nightlife: 5, Interest.photography: 4,
        }),
        pace=_explicit(PaceLevel.packed),
        crowd_tolerance=_explicit(6),
        iconic_offbeat_dial=_explicit(5),
    ),
    accommodation=AccommodationPrefs(property_character=_explicit([StayCharacter.boutique])),
    transport=TransportPrefs(max_drive_hours_per_day=_explicit(3)),
)

PERSONA_3_MULTIGEN_FAMILY = TravellerProfile(
    fundamentals=TripFundamentals(
        travel_dates=_explicit("5-11 January 2027"),
        trip_duration=_explicit(6),
        origin=_explicit("Mumbai"),
    ),
    party=PartyProfile(
        group_composition=_explicit("2 adults, 1 senior (68), 1 child (10)"),
        mobility=_explicit("senior has limited stamina, avoid stairs and long climbs"),
        dietary=_explicit([DietaryProfile.jain]),
        prior_experience=_explicit("family has visited Rajasthan once before"),
    ),
    budget=BudgetProfile(budget_style=_explicit(BudgetStyle.mid_range)),
    taste=TasteProfile(
        interest_weights=_explicit({
            Interest.forts_palaces: 6, Interest.spirituality_temples: 6, Interest.food: 5,
        }),
        pace=_explicit(PaceLevel.relaxed),
        crowd_tolerance=_explicit(4),
        iconic_offbeat_dial=_explicit(2),
    ),
    accommodation=AccommodationPrefs(
        property_character=_explicit([StayCharacter.boutique, StayCharacter.chain]),
        must_have_amenities=_explicit(["lift"]),
    ),
    transport=TransportPrefs(max_drive_hours_per_day=_explicit(3)),
)

PERSONA_4_BACKPACKER_SOLO_FEMALE = TravellerProfile(
    fundamentals=TripFundamentals(
        travel_dates=_explicit("20-27 November 2026"),
        trip_duration=_explicit(7),
        origin=_explicit("Berlin"),
        entry_exit_prefs=_explicit("open-jaw is fine"),
    ),
    party=PartyProfile(
        group_composition=_explicit("1 adult"),
        mobility=_explicit("no mobility constraints"),
        dietary=_explicit([]),
        nationality=_explicit("German"),
        solo_female_mode=_explicit(True),
        prior_experience=_explicit("first time in India"),
    ),
    budget=BudgetProfile(
        total_budget=_explicit("Rs 35,000 total, backpacker budget"),
        budget_style=_explicit(BudgetStyle.backpacker),
    ),
    taste=TasteProfile(
        interest_weights=_explicit({
            Interest.forts_palaces: 7, Interest.desert_dunes: 8, Interest.photography: 5, Interest.food: 6,
        }),
        pace=_explicit(PaceLevel.balanced),
        crowd_tolerance=_explicit(6),
        iconic_offbeat_dial=_explicit(6),
    ),
    accommodation=AccommodationPrefs(property_character=_explicit([StayCharacter.hostel])),
    transport=TransportPrefs(max_drive_hours_per_day=_explicit(5)),
)

PERSONA_5_LUXURY = TravellerProfile(
    fundamentals=TripFundamentals(
        travel_dates=_explicit("1-8 December 2026"),
        trip_duration=_explicit(7),
        origin=_explicit("New York"),
        entry_exit_prefs=_explicit("round trip, returning to the same city"),
    ),
    party=PartyProfile(
        group_composition=_explicit("2 adults"),
        mobility=_explicit("no mobility constraints"),
        dietary=_explicit([]),
        nationality=_explicit("American"),
        prior_experience=_explicit("return visitor to India"),
    ),
    budget=BudgetProfile(
        total_budget=_explicit("$15,000 for two, no expense spared"),
        budget_style=_explicit(BudgetStyle.luxury),
        splurge_priorities=_explicit(["stays", "experiences"]),
    ),
    taste=TasteProfile(
        interest_weights=_explicit({
            Interest.forts_palaces: 8, Interest.food: 7, Interest.photography: 5, Interest.crafts_textiles: 4,
        }),
        pace=_explicit(PaceLevel.relaxed),
        crowd_tolerance=_explicit(3),
        iconic_offbeat_dial=_explicit(4),
        # Dial polarity per the §5 contract / app/dal/scoring.Dials: 0 =
        # luxury, 10 = authenticity. A luxury-first persona sits at the LOW
        # end. (Was 9 -- inverted, masking an equally-inverted trigger in
        # app/agents/experiences.py.)
        luxury_authenticity_dial=_explicit(1),
    ),
    accommodation=AccommodationPrefs(
        property_character=_explicit([StayCharacter.palace]),
        one_splurge_night=_explicit(True),
    ),
    transport=TransportPrefs(max_drive_hours_per_day=_explicit(6)),
)

GOLDEN_PERSONAS = {
    "international_couple": PERSONA_1_INTERNATIONAL_COUPLE,
    "domestic_weekender": PERSONA_2_DOMESTIC_WEEKENDER,
    "multigen_family": PERSONA_3_MULTIGEN_FAMILY,
    "backpacker_solo_female": PERSONA_4_BACKPACKER_SOLO_FEMALE,
    "luxury": PERSONA_5_LUXURY,
}

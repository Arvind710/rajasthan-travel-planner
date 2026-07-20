"""Golden trips (Phase 4 §4.8, extended to 12 by Phase 9 §4.1): scripted
personas from problem-statement §4, fully-specified `TravellerProfile`s
(fixed inputs).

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

# --- Phase 9 (EV-P9-02): golden trips v0's 5 -> 12 personas, covering the
# remaining problem-statement §4 archetypes (photography/culture enthusiast,
# honeymoon/anniversary couple) plus edge-case-load-bearing profiles already
# named across evals.md's Suite G/J scenarios (repeat-visitor offbeat
# weighting, toddlers age-gate, wheelchair accessibility, Jain+laal-maas
# mixed-diet couple, senior+packed fatigue cap) so the full rubric (dietary,
# budget, ethics, verification, ledger) runs against them too, not just the
# original 5.

PERSONA_6_PHOTOGRAPHY_CULTURE = TravellerProfile(
    fundamentals=TripFundamentals(
        travel_dates=_explicit("18-25 November 2026"),
        trip_duration=_explicit(8),
        origin=_explicit("San Francisco"),
        entry_exit_prefs=_explicit("round trip, returning to the same city"),
    ),
    party=PartyProfile(
        group_composition=_explicit("2 adults"),
        mobility=_explicit("no mobility constraints"),
        dietary=_explicit([]),
        nationality=_explicit("American"),
        prior_experience=_explicit("been to India once before, first time in Rajasthan"),
    ),
    budget=BudgetProfile(budget_style=_explicit(BudgetStyle.premium)),
    taste=TasteProfile(
        interest_weights=_explicit({
            Interest.photography: 9, Interest.crafts_textiles: 6, Interest.architecture_stepwells: 5, Interest.spirituality_temples: 3,
        }),
        pace=_explicit(PaceLevel.relaxed),
        crowd_tolerance=_explicit(4),
        iconic_offbeat_dial=_explicit(6),
        photography_intent=_explicit("golden-hour landscapes, festival portraits, artisan-at-work shots"),
    ),
    accommodation=AccommodationPrefs(property_character=_explicit([StayCharacter.haveli, StayCharacter.boutique])),
    transport=TransportPrefs(max_drive_hours_per_day=_explicit(6)),
)

PERSONA_7_HONEYMOON_COUPLE = TravellerProfile(
    fundamentals=TripFundamentals(
        travel_dates=_explicit("10-15 February 2027"),
        trip_duration=_explicit(5),
        origin=_explicit("Bangalore"),
        entry_exit_prefs=_explicit("round trip, returning to Bangalore"),
    ),
    party=PartyProfile(
        group_composition=_explicit("2 adults"),
        mobility=_explicit("no mobility constraints"),
        dietary=_explicit([]),
        prior_experience=_explicit("been to India many times, first time together in Rajasthan"),
        special_occasion=_explicit("honeymoon"),
    ),
    budget=BudgetProfile(
        total_budget=_explicit("Rs 2,00,000 for two, excluding flights"),
        budget_style=_explicit(BudgetStyle.premium),
        splurge_priorities=_explicit(["stays"]),
    ),
    taste=TasteProfile(
        interest_weights=_explicit({Interest.forts_palaces: 6, Interest.food: 6, Interest.photography: 5}),
        pace=_explicit(PaceLevel.relaxed),
        crowd_tolerance=_explicit(3),
        iconic_offbeat_dial=_explicit(4),
    ),
    accommodation=AccommodationPrefs(
        property_character=_explicit([StayCharacter.palace, StayCharacter.haveli]),
        one_splurge_night=_explicit(True),
        location_pref=_explicit("lakeside or lake-view, privacy over central location"),
    ),
    transport=TransportPrefs(max_drive_hours_per_day=_explicit(5)),
)

PERSONA_8_REPEAT_VISITOR_OFFBEAT = TravellerProfile(
    fundamentals=TripFundamentals(
        travel_dates=_explicit("3-9 January 2027"),
        trip_duration=_explicit(6),
        origin=_explicit("Mumbai"),
    ),
    party=PartyProfile(
        group_composition=_explicit("2 adults"),
        mobility=_explicit("no mobility constraints"),
        dietary=_explicit([]),
        prior_experience=_explicit("third trip to Rajasthan, already done the classic Jaipur-Udaipur-Jodhpur circuit"),
    ),
    budget=BudgetProfile(budget_style=_explicit(BudgetStyle.mid_range)),
    taste=TasteProfile(
        interest_weights=_explicit({
            Interest.rural_life: 8, Interest.architecture_stepwells: 7, Interest.crafts_textiles: 6, Interest.spirituality_temples: 3,
        }),
        pace=_explicit(PaceLevel.balanced),
        crowd_tolerance=_explicit(6),
        # 0=iconic, 10=offbeat (app/dal/scoring.Dials polarity) -- deliberately
        # >=7 to trigger the EV-P9-02 offbeat-weighting proof.
        iconic_offbeat_dial=_explicit(9),
    ),
    accommodation=AccommodationPrefs(property_character=_explicit([StayCharacter.homestay, StayCharacter.boutique])),
    transport=TransportPrefs(max_drive_hours_per_day=_explicit(5)),
)

PERSONA_9_TODDLERS_FAMILY = TravellerProfile(
    fundamentals=TripFundamentals(
        travel_dates=_explicit("12-18 December 2026"),
        trip_duration=_explicit(6),
        origin=_explicit("Delhi"),
    ),
    party=PartyProfile(
        group_composition=_explicit("2 adults, 1 toddler (2), 1 child (6)"),
        mobility=_explicit("stroller-friendly paths preferred, avoid long climbs with the toddler"),
        health=_explicit("toddler naps daily, needs a midday break in the schedule"),
        dietary=_explicit([DietaryProfile.veg]),
        prior_experience=_explicit("first family trip to Rajasthan"),
    ),
    budget=BudgetProfile(budget_style=_explicit(BudgetStyle.mid_range)),
    taste=TasteProfile(
        interest_weights=_explicit({Interest.forts_palaces: 5, Interest.wildlife: 5, Interest.food: 5}),
        pace=_explicit(PaceLevel.relaxed),
        crowd_tolerance=_explicit(4),
        iconic_offbeat_dial=_explicit(4),
    ),
    accommodation=AccommodationPrefs(
        property_character=_explicit([StayCharacter.boutique, StayCharacter.chain]),
        must_have_amenities=_explicit(["lift"]),
    ),
    transport=TransportPrefs(max_drive_hours_per_day=_explicit(2)),
)

PERSONA_10_WHEELCHAIR_USER = TravellerProfile(
    fundamentals=TripFundamentals(
        travel_dates=_explicit("8-13 October 2026"),
        trip_duration=_explicit(5),
        origin=_explicit("Chicago"),
        entry_exit_prefs=_explicit("round trip, returning to the same city"),
    ),
    party=PartyProfile(
        group_composition=_explicit("2 adults"),
        mobility=_explicit("wheelchair user, needs step-free/wheelchair-accessible attractions and stays only"),
        dietary=_explicit([]),
        nationality=_explicit("American"),
        prior_experience=_explicit("first time in India"),
    ),
    budget=BudgetProfile(budget_style=_explicit(BudgetStyle.premium)),
    taste=TasteProfile(
        interest_weights=_explicit({Interest.forts_palaces: 6, Interest.food: 6, Interest.architecture_stepwells: 4}),
        pace=_explicit(PaceLevel.relaxed),
        crowd_tolerance=_explicit(5),
        iconic_offbeat_dial=_explicit(4),
    ),
    accommodation=AccommodationPrefs(
        property_character=_explicit([StayCharacter.boutique, StayCharacter.chain]),
        must_have_amenities=_explicit(["lift", "wheelchair accessible room"]),
    ),
    transport=TransportPrefs(max_drive_hours_per_day=_explicit(5)),
)

PERSONA_11_JAIN_LAALMAAS_COUPLE = TravellerProfile(
    fundamentals=TripFundamentals(
        travel_dates=_explicit("22-27 January 2027"),
        trip_duration=_explicit(5),
        origin=_explicit("Ahmedabad"),
    ),
    party=PartyProfile(
        group_composition=_explicit("2 adults"),
        mobility=_explicit("no mobility constraints"),
        # `PartyProfile.dietary` is AND-semantics in app/agents/food.py
        # (_dietary_safe_candidates requires a SINGLE venue to satisfy every
        # listed tag simultaneously) -- it models one shared constraint the
        # group's meals must jointly clear, not "different members have
        # different needs" (a [jain, non_veg] list would demand a venue
        # that's both at once, which is never real and silently zeroed every
        # meal when first modeled that way here). The group's shared,
        # binding constraint is strict Jain (EC-A-14); "wants to try laal
        # maas at least once" is the other partner's occasional departure,
        # not a joint per-venue requirement -- exercised at the KB level
        # (Handi Restaurant, Jaipur, genuinely serves laal maas) rather than
        # forced into every scheduled group meal.
        dietary=_explicit([DietaryProfile.jain]),
        prior_experience=_explicit("been to Rajasthan once before"),
    ),
    budget=BudgetProfile(budget_style=_explicit(BudgetStyle.mid_range)),
    taste=TasteProfile(
        interest_weights=_explicit({Interest.forts_palaces: 6, Interest.food: 7, Interest.spirituality_temples: 4}),
        pace=_explicit(PaceLevel.balanced),
        crowd_tolerance=_explicit(5),
        iconic_offbeat_dial=_explicit(4),
    ),
    accommodation=AccommodationPrefs(property_character=_explicit([StayCharacter.boutique, StayCharacter.haveli])),
    transport=TransportPrefs(max_drive_hours_per_day=_explicit(5)),
)

PERSONA_12_SENIOR_PACKED = TravellerProfile(
    fundamentals=TripFundamentals(
        travel_dates=_explicit("14-21 November 2026"),
        trip_duration=_explicit(7),
        origin=_explicit("Pune"),
    ),
    party=PartyProfile(
        group_composition=_explicit("2 seniors (70, 72)"),
        mobility=_explicit("no mobility aids needed, prefers minimal stairs"),
        health=_explicit("generally fit but tires by late afternoon"),
        dietary=_explicit([DietaryProfile.veg]),
        prior_experience=_explicit("been to Rajasthan decades ago, wants to see it all again"),
    ),
    budget=BudgetProfile(budget_style=_explicit(BudgetStyle.premium)),
    taste=TasteProfile(
        interest_weights=_explicit({Interest.forts_palaces: 7, Interest.spirituality_temples: 6, Interest.food: 5}),
        # Deliberately packed despite the party's age/stamina profile -- this
        # is what EC-C-12's fatigue-cap-and-disclosure mechanism is for.
        pace=_explicit(PaceLevel.packed),
        crowd_tolerance=_explicit(5),
        iconic_offbeat_dial=_explicit(3),
    ),
    accommodation=AccommodationPrefs(
        property_character=_explicit([StayCharacter.boutique, StayCharacter.chain]),
        must_have_amenities=_explicit(["lift"]),
    ),
    transport=TransportPrefs(max_drive_hours_per_day=_explicit(4)),
)

GOLDEN_PERSONAS = {
    "international_couple": PERSONA_1_INTERNATIONAL_COUPLE,
    "domestic_weekender": PERSONA_2_DOMESTIC_WEEKENDER,
    "multigen_family": PERSONA_3_MULTIGEN_FAMILY,
    "backpacker_solo_female": PERSONA_4_BACKPACKER_SOLO_FEMALE,
    "luxury": PERSONA_5_LUXURY,
    "photography_culture": PERSONA_6_PHOTOGRAPHY_CULTURE,
    "honeymoon_couple": PERSONA_7_HONEYMOON_COUPLE,
    "repeat_visitor_offbeat": PERSONA_8_REPEAT_VISITOR_OFFBEAT,
    "toddlers_family": PERSONA_9_TODDLERS_FAMILY,
    "wheelchair_user": PERSONA_10_WHEELCHAIR_USER,
    "jain_laalmaas_couple": PERSONA_11_JAIN_LAALMAAS_COUPLE,
    "senior_packed": PERSONA_12_SENIOR_PACKED,
}

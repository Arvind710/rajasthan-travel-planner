"""Shared synthetic golden-trip KB (Phase 4 §4.8).

One deterministic seeding function used by BOTH the pytest fixtures
(`evals/golden_trips/conftest.py` / `tests/`) and `scripts/record_fixtures.py`
-- so a real LLM call recorded once against this exact data replays
identically in CI forever (fixture keys hash the payload, which is built
from this data). Never mutate existing rows' ids/values without re-recording
fixtures; add new rows instead if you need more coverage.

Deliberately covers, across a handful of cities, every deterministic
itinerary rule Phase 4 §6 requires a unit test for: a Monday-closed iconic
site, indoor vs outdoor attractions (heat rule), a wheelchair-inaccessible
fort next to an accessible palace (mobility hard constraint), crowd-flagged
"iconic" sites (crowd curve), golden-hour-tagged viewpoints (astral), and
enough fort-subtype attractions per city to exercise the no-two-fort-days
diversity rule.
"""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Attraction,
    City,
    ClimateMonthly,
    Dish,
    Event,
    EventDate,
    Experience,
    ModeRule,
    Rental,
    Restaurant,
    RoadMatrix,
    RoyalExperience,
    ScamPattern,
    ScenicRoute,
    Stay,
    TagVocab,
    TasteTag,
    Viewpoint,
)
from app.db.models import TransportLeg as TransportLegRow

_FETCHED_AT = datetime(2026, 1, 1, tzinfo=timezone.utc)
_SRC = "http://mock/golden-trips"

CITY_IDS = ("jaipur", "udaipur", "jodhpur", "jaisalmer", "pushkar")

_CITY_DEFS = [
    {"id": "jaipur", "name": "Jaipur", "lat": 26.9124, "lon": 75.7873, "ideal_nights": 3},
    {"id": "udaipur", "name": "Udaipur", "lat": 24.5854, "lon": 73.7125, "ideal_nights": 3},
    {"id": "jodhpur", "name": "Jodhpur", "lat": 26.2389, "lon": 73.0243, "ideal_nights": 2},
    {"id": "jaisalmer", "name": "Jaisalmer", "lat": 26.9157, "lon": 70.9083, "ideal_nights": 2},
    {"id": "pushkar", "name": "Pushkar", "lat": 26.4899, "lon": 74.5511, "ideal_nights": 1},
]

_CITY_TAGS = {
    "jaipur": {"forts_palaces": 8, "crafts_textiles": 6, "food": 6},
    "udaipur": {"forts_palaces": 7, "photography": 7, "nightlife": 4},
    "jodhpur": {"forts_palaces": 8, "desert_dunes": 3},
    "jaisalmer": {"desert_dunes": 9, "forts_palaces": 6},
    "pushkar": {"spirituality_temples": 8, "crowded": 5},
}

# (origin, destination, hours) -- inserted both directions.
_ROAD_LEGS = [
    ("jaipur", "udaipur", 6.5),
    ("jaipur", "jodhpur", 5.0),
    ("jaipur", "jaisalmer", 9.0),
    ("jaipur", "pushkar", 2.5),
    ("udaipur", "jodhpur", 6.0),
    ("udaipur", "jaisalmer", 6.5),
    ("udaipur", "pushkar", 7.0),
    ("jodhpur", "jaisalmer", 5.0),
    ("jodhpur", "pushkar", 5.5),
    ("jaisalmer", "pushkar", 8.0),
]

# id, name, city, subtype, indoor, crowd_class, wheelchair_accessible,
# visit_duration_minutes, photo_golden_hour, open_on(None=every day), tags
_ATTRACTIONS = [
    ("attr-amber-fort", "Amber Fort", "jaipur", "fort", False, "iconic", False, 150, True, None,
     {"forts_palaces": 9, "iconic": 5, "crowded": 4}),
    ("attr-city-palace-jaipur", "City Palace Jaipur", "jaipur", "palace", False, "normal", True, 120, False, None,
     {"forts_palaces": 7, "architecture_stepwells": 3}),
    ("attr-jantar-mantar", "Jantar Mantar", "jaipur", "observatory", False, "normal", True, 90, False, None,
     # Phase 9 (EV-P9-02): a real, non-classic-circuit UNESCO site relative
     # to Amber/Hawa Mahal/City Palace's tourist-trail dominance -- tagging
     # an EXISTING row (rather than adding a new competing attraction) so
     # the repeat-visitor offbeat-weighting proof has real supply without
     # perturbing the free-slot economy other golden personas' ethics/royal-
     # experience assertions depend on (see PROGRESS.md for the incident).
     {"architecture_stepwells": 8, "photography": 5, "offbeat": 1}),
    ("attr-nahargarh-fort", "Nahargarh Fort", "jaipur", "fort", False, "normal", False, 120, True, None,
     {"forts_palaces": 8, "photography": 7}),
    ("attr-hawa-mahal", "Hawa Mahal", "jaipur", "palace", False, "iconic", True, 45, False,
     ["tue", "wed", "thu", "fri", "sat", "sun"],  # closed Monday
     {"forts_palaces": 6, "iconic": 6, "crowded": 6, "photography": 6}),
    ("attr-birla-mandir", "Birla Mandir", "jaipur", "temple", True, "normal", True, 45, False, None,
     {"spirituality_temples": 8, "offbeat": 1}),
    ("attr-johari-bazaar", "Johari Bazaar", "jaipur", "market", False, "normal", True, 90, False, None,
     {"crafts_textiles": 7, "food": 5, "offbeat": 1}),

    ("attr-city-palace-udaipur", "City Palace Udaipur", "udaipur", "palace", False, "iconic", True, 150, False, None,
     {"forts_palaces": 9, "architecture_stepwells": 5}),
    ("attr-lake-pichola", "Lake Pichola Boat Ride", "udaipur", "lake", False, "normal", True, 60, True, None,
     {"photography": 8, "nightlife": 2}),
    ("attr-jagdish-temple", "Jagdish Temple", "udaipur", "temple", True, "normal", False, 30, False, None,
     {"spirituality_temples": 7}),
    ("attr-saheliyon-ki-bari", "Saheliyon ki Bari", "udaipur", "garden", False, "normal", True, 45, False, None,
     {"rural_life": 4, "photography": 3}),
    ("attr-bagore-ki-haveli", "Bagore ki Haveli", "udaipur", "haveli", True, "normal", True, 60, False, None,
     {"crafts_textiles": 6, "nightlife": 5}),
    ("attr-monsoon-palace", "Monsoon Palace", "udaipur", "palace", False, "normal", False, 60, True, None,
     {"photography": 7, "forts_palaces": 5}),
    ("attr-fateh-sagar", "Fateh Sagar Lake Viewpoint", "udaipur", "lake", False, "normal", True, 45, False, None,
     {"photography": 5}),

    ("attr-mehrangarh-fort", "Mehrangarh Fort", "jodhpur", "fort", False, "iconic", False, 150, True, None,
     {"forts_palaces": 9, "iconic": 6}),
    ("attr-jaswant-thada", "Jaswant Thada", "jodhpur", "cenotaph", False, "normal", True, 45, False, None,
     {"architecture_stepwells": 5}),
    ("attr-umaid-bhawan", "Umaid Bhawan Palace Museum", "jodhpur", "palace", True, "normal", True, 60, False, None,
     {"forts_palaces": 6}),
    ("attr-clock-tower-market", "Clock Tower Market", "jodhpur", "market", False, "normal", True, 60, False, None,
     {"food": 6, "crafts_textiles": 5}),

    ("attr-jaisalmer-fort", "Jaisalmer Fort", "jaisalmer", "fort", False, "iconic", False, 150, False, None,
     {"forts_palaces": 9, "desert_dunes": 5}),
    ("attr-patwon-ki-haveli", "Patwon ki Haveli", "jaisalmer", "haveli", True, "normal", False, 60, False, None,
     {"crafts_textiles": 7}),
    ("attr-sam-dunes", "Sam Sand Dunes Desert Safari", "jaisalmer", "desert", False, "normal", False, 180, True, None,
     {"desert_dunes": 9, "photography": 6}),
    ("attr-gadisar-lake", "Gadisar Lake", "jaisalmer", "lake", False, "normal", True, 45, True, None,
     {"photography": 6, "rural_life": 3}),
    ("attr-desert-culture-centre", "Desert Culture Centre & Museum", "jaisalmer", "museum", True, "normal", True, 45, False, None,
     {"crafts_textiles": 5, "spirituality_temples": 2}),

    ("attr-pushkar-ghats", "Pushkar Lake Ghats", "pushkar", "lake", False, "iconic", True, 45, False, None,
     {"spirituality_temples": 6}),
    ("attr-brahma-temple", "Brahma Temple", "pushkar", "temple", True, "normal", False, 30, False, None,
     {"spirituality_temples": 8}),

    # --- Phase 9 (EV-P9-02): "offbeat"-structural-tagged sites, additive,
    # one to two per city -- proves the repeat-visitor golden persona's
    # iconic_offbeat_dial>=7 boost (app/dal/scoring.taste_score) actually has
    # real offbeat supply to surface, not just a dial with nothing to pull
    # toward. Real, well-known-to-locals (if not to first-timers) places, in
    # keeping with this file's "invent nothing, use real names" convention.
    ("attr-panna-meena-kund", "Panna Meena ka Kund", "jaipur", "stepwell", False, "normal", False, 30, True, None,
     {"architecture_stepwells": 8, "offbeat": 2, "photography": 5}),
    ("attr-ahar-cenotaphs", "Ahar Cenotaphs", "udaipur", "cenotaph", False, "normal", True, 30, False, None,
     {"rural_life": 5, "offbeat": 2, "architecture_stepwells": 3}),
    ("attr-rao-jodha-park", "Rao Jodha Desert Rock Park", "jodhpur", "nature_park", False, "normal", True, 60, True, None,
     {"desert_dunes": 5, "offbeat": 2, "rural_life": 3}),
    ("attr-kuldhara-village", "Kuldhara Abandoned Village", "jaisalmer", "ghost_village", False, "normal", True, 45, True, None,
     {"offbeat": 3, "rural_life": 6}),
    ("attr-merta-road-stepwell", "Merta Road Stepwell", "pushkar", "stepwell", False, "normal", True, 30, False, None,
     {"architecture_stepwells": 6, "offbeat": 2, "rural_life": 4}),
]

# --- Phase 5: stays / restaurants / dishes / experiences / viewpoints /
# climate / scam patterns / mode rules / transport legs / rentals / scenic
# routes -- additive only (never mutates an existing row above) so the
# Phase 4 itinerary/routing fixture hashes are untouched. Tag vocabulary
# here matches what the Phase 5 DAL modules actually read (see
# app/dal/food.py / app/dal/experiences.py's own documented conventions).

# id, name, city, tier, price_band, amenities, tags
_STAYS = [
    # "neighbourhood_vetted" (EC-J-02): a Phase 5 solo-female-mode-only tag,
    # same overload pattern as restaurants' dietary_*/legendary_institution
    # tags -- deliberately present on only one budget-band stay per city so
    # golden-trip tests exercise both "a vetted stay exists" (Jaipur) and
    # "none confirmed yet, honestly flagged" (every other city) branches.
    ("stay-jaipur-budget", "Hostel Jaipur", "jaipur", "hostel", "budget", [], {"authentic": 7, "neighbourhood_vetted": 1}),
    ("stay-jaipur-midrange", "Haveli Boutique Jaipur", "jaipur", "boutique haveli", "mid_range", ["lift"], {"authentic": 6}),
    ("stay-jaipur-splurge", "Heritage Palace Jaipur", "jaipur", "palace", "splurge", ["pool", "lift"], {"luxury": 8, "iconic": 6}),
    ("stay-udaipur-budget", "Zostel Udaipur", "udaipur", "hostel", "budget", [], {"authentic": 7}),
    ("stay-udaipur-midrange", "Lake View Haveli", "udaipur", "heritage haveli", "mid_range", ["lift"], {"authentic": 6}),
    ("stay-udaipur-splurge", "Island Palace Udaipur", "udaipur", "ultra palace", "splurge", ["pool", "lift"], {"luxury": 9, "iconic": 7}),
    ("stay-jodhpur-budget", "Blue City Hostel", "jodhpur", "hostel", "budget", [], {"authentic": 7}),
    ("stay-jodhpur-midrange", "Fort View Haveli", "jodhpur", "boutique heritage", "mid_range", ["lift"], {"authentic": 6}),
    ("stay-jaisalmer-budget", "Desert Hostel", "jaisalmer", "hostel", "budget", [], {"authentic": 7}),
    ("stay-jaisalmer-midrange", "Fort Haveli Jaisalmer", "jaisalmer", "heritage haveli", "mid_range", ["pool"], {"authentic": 6}),
    ("stay-pushkar-budget", "Pushkar Guesthouse", "pushkar", "homestay", "budget", [], {"authentic": 6}),
    ("stay-pushkar-midrange", "Lake View Pushkar", "pushkar", "boutique", "mid_range", ["lift"], {"authentic": 6}),
]

# id, name, city, cuisine, price_band, description, tags (incl. dietary_*/street_stall/legendary_institution)
_RESTAURANTS = [
    ("rest-jaipur-lmb", "Laxmi Misthan Bhandar", "jaipur", "Rajasthani Vegetarian", "budget",
     "Iconic pure-veg institution in Johari Bazaar, open since 1954.",
     {"dietary_veg": 1, "dietary_jain": 1, "legendary_institution": 1, "food": 8}),
    ("rest-jaipur-streetstall", "Street Chaat Corner", "jaipur", "Street Food", "budget",
     "Popular roadside chaat stall near the old city.", {"street_stall": 1, "dietary_veg": 1, "food": 6}),
    ("rest-jaipur-nonveg", "Handi Restaurant", "jaipur", "Mughlai", "mid_range",
     "Popular non-veg Mughlai spot, known for its laal maas.", {"dietary_non_veg": 1, "food": 5}),
    ("rest-udaipur-legend", "Ambrai Restaurant", "udaipur", "Multi-cuisine", "premium",
     "Lakeside dining with a classic palace view.", {"legendary_institution": 1, "dietary_veg": 1, "dietary_non_veg": 1, "food": 7}),
    ("rest-udaipur-vegan", "Millets of Mewar", "udaipur", "Healthy/Vegan", "mid_range",
     "Health-focused vegan cafe.", {"dietary_vegan": 1, "dietary_veg": 1, "food": 5}),
    ("rest-udaipur-streetstall", "Ghat Chaat Stall", "udaipur", "Street Food", "budget",
     "Street stall by the ghats.", {"street_stall": 1, "dietary_veg": 1, "food": 4}),
    ("rest-jodhpur-legend", "Omelette Shop Jodhpur", "jodhpur", "Street Food", "budget",
     "Famous street breakfast institution near the clock tower.", {"legendary_institution": 1, "street_stall": 1, "dietary_non_veg": 1, "food": 6}),
    ("rest-jodhpur-veg", "Gypsy Restaurant", "jodhpur", "Rajasthani Vegetarian", "mid_range",
     "Thali specialist popular with families.", {"dietary_veg": 1, "dietary_jain": 1, "food": 6}),
    ("rest-jaisalmer-veg", "Jaisal Thali House", "jaisalmer", "Rajasthani Vegetarian", "budget",
     "Desert thali specialist.", {"dietary_veg": 1, "dietary_jain": 1, "food": 5}),
    ("rest-jaisalmer-nonveg", "Desert Grill", "jaisalmer", "Non-veg BBQ", "mid_range",
     "Rooftop grill overlooking the fort.", {"dietary_non_veg": 1, "food": 5}),
    ("rest-pushkar-veg", "Pushkar Pure Veg", "pushkar", "Rajasthani Vegetarian", "budget",
     "Pure-veg dining, in keeping with the holy town's norms.", {"dietary_veg": 1, "dietary_jain": 1, "dietary_vegan": 1, "food": 5}),
]

# id, name, city, tags
_DISHES = [
    ("dish-jaipur-ghevar", "Ghevar", "jaipur", {"food": 8}),
    ("dish-jaipur-laalmaas", "Laal Maas", "jaipur", {"food": 6}),
    ("dish-udaipur-daalbaati", "Dal Baati Churma", "udaipur", {"food": 7}),
    ("dish-jodhpur-mirchibada", "Mirchi Bada", "jodhpur", {"food": 6}),
    ("dish-jaisalmer-kersangri", "Ker Sangri", "jaisalmer", {"food": 6}),
    ("dish-pushkar-malpua", "Malpua", "pushkar", {"food": 5}),
]

# id, name, city, ethics_tags, booking_window_days, description, tags
_EXPERIENCES = [
    ("exp-jaipur-balloon", "Hot Air Balloon Jaipur", "jaipur", [], 7, "Sunrise hot-air-balloon ride over Amber Fort.", {"photography": 8}),
    ("exp-jaipur-blockprint", "Bagru Block Printing Workshop", "jaipur", [], None, "Hands-on traditional block-printing workshop.", {"crafts_textiles": 7}),
    ("exp-udaipur-privatedinner", "Private Lakeside Dinner", "udaipur", [], None, "A candlelit private dinner overlooking the lake.", {"food": 5}),
    ("exp-jaipur-elephant", "Elephant Ride to Amber Fort", "jaipur", ["unethical:elephant_ride"], None, "Elephant ride up to Amber Fort.", {"forts_palaces": 3}),
    ("exp-jaipur-jeep", "Jeep Ride to Amber Fort", "jaipur", ["jeep_alternative"], None, "Welfare-friendly jeep ride up to Amber Fort.", {"forts_palaces": 5}),
    ("exp-jaisalmer-camel-good", "Welfare-Certified Camel Safari", "jaisalmer", ["animal_operator", "welfare_certified"], 90, "Camel safari with a welfare-certified operator.", {"desert_dunes": 7}),
    ("exp-jaisalmer-camel-bad", "Budget Camel Safari", "jaisalmer", ["animal_operator"], None, "Camel safari; no welfare certification on file.", {"desert_dunes": 6}),
    ("exp-jodhpur-zipline", "Mehrangarh Zipline", "jodhpur", [], None, "Zipline across the fort ramparts.", {"forts_palaces": 4}),
    # Phase 9 (EV-P9-02): more offbeat supply, matching the repeat-visitor
    # golden persona's rural_life/crafts_textiles interest weights.
    ("exp-jaipur-villagewalk", "Rural Village Walking Tour near Jaipur", "jaipur", [], None,
     "A guided walk through a village outside the tourist core, meeting local block-printing artisans.",
     {"rural_life": 7, "offbeat": 2, "crafts_textiles": 4}),
    ("exp-pushkar-villagewalk", "Off-the-Path Village Walk near Pushkar", "pushkar", [], None,
     "A walk through farmland and a village rarely visited by tourists.", {"rural_life": 7, "offbeat": 2}),
]

_ROYAL_EXPERIENCES = [
    ("royal-udaipur-dinner", "Jag Mandir Royal Dinner", "udaipur", "A private, royal-style dinner on Jag Mandir island."),
    ("royal-jaipur-reception", "City Palace Royal Reception", "jaipur", "An exclusive royal-style reception experience."),
]

# id, name, city, description, best_time, best_months, drone_allowed, tags
_VIEWPOINTS = [
    ("view-jaipur-nahargarh", "Nahargarh Sunset Point", "jaipur", "Sweeping sunset view over Jaipur city.", "sunset", [10, 11, 12, 1, 2, 3], True, {"photography": 7}),
    ("view-udaipur-karni", "Karni Mata Ropeway Viewpoint", "udaipur", "Panoramic views of Udaipur's lakes.", "sunset", None, False, {"photography": 6}),
]

# city, month, temp_min, temp_max, rain_mm
_CLIMATE_MONTHLY = [
    (city_id, month, tmin, tmax, rain)
    for city_id in CITY_IDS
    for month, tmin, tmax, rain in [
        (1, 8.0, 22.0, 5.0), (2, 11.0, 26.0, 4.0), (4, 21.0, 38.0, 3.0),
        (5, 26.0, 42.0, 5.0), (6, 28.0, 41.0, 30.0), (11, 12.0, 27.0, 2.0), (12, 8.0, 23.0, 4.0),
    ]
]

# id, name, city, description
_SCAM_PATTERNS = [
    ("scam-jaipur-gem", "Gem export scam", "jaipur", "Touts lure tourists into fake 'gem export' investment schemes near the markets."),
    ("scam-udaipur-boat", "Overpriced boat-ticket touts", "udaipur", "Unlicensed touts sell inflated boat-ride tickets near the ghats."),
    ("scam-jodhpur-shop", "Commission shopping detours", "jodhpur", "Auto drivers detour to commission shops, falsely claiming attractions are closed."),
    ("scam-jaisalmer-camel", "Camel-safari overcharging", "jaisalmer", "Unlicensed operators overcharge and understaff overnight desert camps."),
    ("scam-pushkar-flower", "'Free' flower-ritual scam", "pushkar", "Touts pressure a 'free' puja flower offering, then demand a large payment."),
]

_MODE_RULES: list[dict[str, Any]] = [
    {"leg_pattern": "any", "months": [5, 6], "profile_predicates": {}, "recommended_mode": None,
     "veto_modes": ["bike"], "reasoning_text": "Too hot for two-wheelers in peak summer."},
    {"leg_pattern": "jaipur_udaipur", "months": [], "profile_predicates": {}, "recommended_mode": "train",
     "veto_modes": [], "reasoning_text": "A comfortable direct train service connects these two cities."},
    {"leg_pattern": "udaipur_jaipur", "months": [], "profile_predicates": {}, "recommended_mode": "train",
     "veto_modes": [], "reasoning_text": "A comfortable direct train service connects these two cities."},
    {"leg_pattern": "jodhpur_jaisalmer", "months": [], "profile_predicates": {}, "recommended_mode": "car_with_driver",
     "veto_modes": [], "reasoning_text": "Direct trains are infrequent; a private car covers this desert stretch faster door to door."},
    {"leg_pattern": "any", "months": [], "profile_predicates": {"budget": "luxury"}, "recommended_mode": "palace_on_wheels",
     "veto_modes": [], "reasoning_text": "At a luxury budget, the heritage train replaces both hotel and transport for a night."},
]

# id, name, origin, destination, mode
_TRANSPORT_LEGS = [
    ("leg-jaipur-udaipur-train", "Chetak Express (Jaipur -> Udaipur)", "jaipur", "udaipur", "train"),
    ("leg-udaipur-jaipur-train", "Chetak Express (Udaipur -> Jaipur)", "udaipur", "jaipur", "train"),
]

_RENTALS = [
    ("rental-jaisalmer-car", "Thar Desert Car Rentals", "jaisalmer", "Car with driver available, typical rate Rs 3,000/day including fuel within city limits."),
    ("rental-udaipur-car", "Lake City Car Hire", "udaipur", "Car-with-driver service, day rate approx Rs 2,800 for local sightseeing."),
]

_SCENIC_ROUTES = [
    ("scenic-jaipur-udaipur", "Ajmer-Pushkar Scenic Detour", "jaipur", ["jaipur", "Nahargarh viewpoint detour", "Ajmer old town", "udaipur"]),
]

_EVENTS = [
    ("event-pushkar-camel-fair", "Pushkar Camel Fair", "pushkar", "A major camel and livestock fair with cultural performances.", 2026, "2026-11-21", "2026-11-25"),
]

_ALL_TAGS = sorted(
    {tag for _, _, _, _, _, _, _, _, _, _, tags in _ATTRACTIONS for tag in tags}
    | {tag for tags in _CITY_TAGS.values() for tag in tags}
    | {tag for *_rest, tags in _STAYS for tag in tags}
    | {tag for *_rest, tags in _RESTAURANTS for tag in tags}
    | {tag for *_rest, tags in _DISHES for tag in tags}
    | {tag for *_rest, tags in _EXPERIENCES for tag in tags}
    | {tag for *_rest, tags in _VIEWPOINTS for tag in tags}
)


async def seed_golden_kb(session: AsyncSession) -> dict[str, str]:
    """Inserts the full synthetic KB. Returns {city_name_lower: city_id}."""
    for tag in _ALL_TAGS:
        session.add(TagVocab(tag=tag, description=f"golden-trip fixture tag: {tag}"))

    city_id_by_name: dict[str, str] = {}
    for c in _CITY_DEFS:
        session.add(
            City(
                id=c["id"], name=c["name"], slug=c["id"],
                geo_lat=c["lat"], geo_lon=c["lon"], ideal_nights=c["ideal_nights"],
                source_url=_SRC, fetched_at=_FETCHED_AT,
            )
        )
        city_id_by_name[c["name"].lower()] = c["id"]
        for tag, weight in _CITY_TAGS[c["id"]].items():
            session.add(TasteTag(entity_table="cities", entity_id=c["id"], tag=tag, weight=weight))

    for origin, dest, hours in _ROAD_LEGS:
        session.add(RoadMatrix(origin_city_id=origin, destination_city_id=dest, road_hours=hours, road_quality="good", scenic_rating=3.5))
        session.add(RoadMatrix(origin_city_id=dest, destination_city_id=origin, road_hours=hours, road_quality="good", scenic_rating=3.5))

    for aid, name, city_id, subtype, indoor, crowd_class, wheelchair, duration, golden_hour, open_on, tags in _ATTRACTIONS:
        city = next(c for c in _CITY_DEFS if c["id"] == city_id)
        kind_data: dict[str, object] = {
            "subtype": subtype,
            "indoor": indoor,
            "crowd_class": crowd_class,
            "wheelchair_accessible": wheelchair,
            "visit_duration_minutes": duration,
            "photo_golden_hour": golden_hour,
        }
        if open_on is not None:
            kind_data["open_on"] = open_on
        session.add(
            Attraction(
                id=aid, name=name, slug=aid, city_id=city_id, kind="monument", kind_data=kind_data,
                geo_lat=city["lat"], geo_lon=city["lon"],
                source_url=_SRC, fetched_at=_FETCHED_AT, confidence=0.9,
            )
        )
        for tag, weight in tags.items():
            session.add(TasteTag(entity_table="attractions", entity_id=aid, tag=tag, weight=weight))

    await _seed_phase5_extras(session)

    await session.flush()
    return city_id_by_name


async def _seed_phase5_extras(session: AsyncSession) -> None:
    """Split out of `seed_golden_kb` purely to keep cyclomatic complexity
    down; still part of the same one seeded KB."""
    await _seed_accommodation_and_food(session)
    await _seed_experiences_and_logistics(session)


async def _seed_accommodation_and_food(session: AsyncSession) -> None:
    """Stays/restaurants/dishes -- Accommodation & Food Agent fixtures."""
    for sid, name, city_id, tier, price_band, amenities, tags in _STAYS:
        session.add(
            Stay(
                id=sid, name=name, slug=sid, city_id=city_id, tier=tier, price_band=price_band,
                amenities=amenities, source_url=_SRC, fetched_at=_FETCHED_AT, confidence=0.85,
            )
        )
        for tag, weight in tags.items():
            session.add(TasteTag(entity_table="stays", entity_id=sid, tag=tag, weight=weight))

    for rid, name, city_id, cuisine, price_band, description, tags in _RESTAURANTS:
        session.add(
            Restaurant(
                id=rid, name=name, slug=rid, city_id=city_id, cuisine=cuisine, price_band=price_band,
                description=description, source_url=_SRC, fetched_at=_FETCHED_AT, confidence=0.85,
            )
        )
        for tag, weight in tags.items():
            session.add(TasteTag(entity_table="restaurants", entity_id=rid, tag=tag, weight=weight))

    for did, name, city_id, tags in _DISHES:
        session.add(Dish(id=did, name=name, slug=did, city_id=city_id, source_url=_SRC, fetched_at=_FETCHED_AT, confidence=0.85))
        for tag, weight in tags.items():
            session.add(TasteTag(entity_table="dishes", entity_id=did, tag=tag, weight=weight))


async def _seed_experiences_and_logistics(session: AsyncSession) -> None:
    """Experiences/royal experiences/viewpoints/wildlife-park closure,
    climate/scam patterns, mode rules/transport legs/rentals/scenic routes,
    and a festival event -- Experiences/Local Intelligence/Transport Agent
    fixtures."""
    # A wildlife-park-style seasonal closure, exercised the same way EC-C-02
    # already tests it for regular attractions (kind_data.closed_months) --
    # genuine park rows live in `attractions`, not `wildlife_parks` (see
    # ingestion/reclassify_wildlife_parks.py).
    session.add(
        Attraction(
            id="attr-desert-national-park", name="Desert National Park", slug="attr-desert-national-park",
            city_id="jaisalmer", kind="wildlife_park", kind_data={"closed_months": [7, 8, 9]},
            source_url=_SRC, fetched_at=_FETCHED_AT, confidence=0.85,
        )
    )

    for eid, name, city_id, ethics_tags, booking_window_days, description, tags in _EXPERIENCES:
        session.add(
            Experience(
                id=eid, name=name, slug=eid, city_id=city_id, ethics_tags=ethics_tags,
                booking_window_days=booking_window_days, description=description,
                source_url=_SRC, fetched_at=_FETCHED_AT, confidence=0.85,
            )
        )
        for tag, weight in tags.items():
            session.add(TasteTag(entity_table="experiences", entity_id=eid, tag=tag, weight=weight))

    for royal_id, name, city_id, description in _ROYAL_EXPERIENCES:
        session.add(
            RoyalExperience(
                id=royal_id, name=name, slug=royal_id, city_id=city_id, description=description,
                source_url=_SRC, fetched_at=_FETCHED_AT, confidence=0.85,
            )
        )

    for vid, name, city_id, description, best_time, best_months, drone_allowed, tags in _VIEWPOINTS:
        session.add(
            Viewpoint(
                id=vid, name=name, slug=vid, city_id=city_id, description=description, best_time=best_time,
                best_months=best_months, drone_allowed=drone_allowed,
                source_url=_SRC, fetched_at=_FETCHED_AT, confidence=0.85,
            )
        )
        for tag, weight in tags.items():
            session.add(TasteTag(entity_table="viewpoints", entity_id=vid, tag=tag, weight=weight))

    for city_id, month, tmin, tmax, rain in _CLIMATE_MONTHLY:
        session.add(ClimateMonthly(city_id=city_id, month=month, temp_min=tmin, temp_max=tmax, rain_mm=rain))

    for pid, name, city_id, description in _SCAM_PATTERNS:
        session.add(
            ScamPattern(
                id=pid, name=name, slug=pid, city_id=city_id, description=description,
                source_url=_SRC, fetched_at=_FETCHED_AT, confidence=0.8,
            )
        )

    await _seed_transport_logistics(session)

    for eid, name, city_id, description, year, start_str, end_str in _EVENTS:
        session.add(
            Event(
                id=eid, name=name, slug=eid, city_id=city_id, description=description,
                source_url=_SRC, fetched_at=_FETCHED_AT, confidence=0.85,
            )
        )
        session.add(
            EventDate(
                event_id=eid, year=year,
                start_date=datetime.fromisoformat(start_str),
                end_date=datetime.fromisoformat(end_str),
            )
        )


async def _seed_transport_logistics(session: AsyncSession) -> None:
    """Mode rules/transport legs/rentals/scenic routes -- Transport Agent
    fixtures, split out purely to keep the caller's complexity down."""
    for rule in _MODE_RULES:
        session.add(ModeRule(**rule))

    for lid, name, origin, dest, mode in _TRANSPORT_LEGS:
        session.add(
            TransportLegRow(
                id=lid, name=name, slug=lid, city_id=origin, origin_city_id=origin, destination_city_id=dest,
                mode=mode, source_url=_SRC, fetched_at=_FETCHED_AT, confidence=0.85,
            )
        )

    for rid, name, city_id, description in _RENTALS:
        session.add(
            Rental(
                id=rid, name=name, slug=rid, city_id=city_id, description=description,
                source_url=_SRC, fetched_at=_FETCHED_AT, confidence=0.85,
            )
        )

    for scid, name, city_id, ordered_stops in _SCENIC_ROUTES:
        session.add(
            ScenicRoute(
                id=scid, name=name, slug=scid, city_id=city_id, ordered_stops=ordered_stops,
                source_url=_SRC, fetched_at=_FETCHED_AT, confidence=0.85,
            )
        )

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

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Attraction, City, RoadMatrix, TagVocab, TasteTag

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
     {"architecture_stepwells": 8, "photography": 5}),
    ("attr-nahargarh-fort", "Nahargarh Fort", "jaipur", "fort", False, "normal", False, 120, True, None,
     {"forts_palaces": 8, "photography": 7}),
    ("attr-hawa-mahal", "Hawa Mahal", "jaipur", "palace", False, "iconic", True, 45, False,
     ["tue", "wed", "thu", "fri", "sat", "sun"],  # closed Monday
     {"forts_palaces": 6, "iconic": 6, "crowded": 6, "photography": 6}),
    ("attr-birla-mandir", "Birla Mandir", "jaipur", "temple", True, "normal", True, 45, False, None,
     {"spirituality_temples": 8}),
    ("attr-johari-bazaar", "Johari Bazaar", "jaipur", "market", False, "normal", True, 90, False, None,
     {"crafts_textiles": 7, "food": 5}),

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
]

_ALL_TAGS = sorted({tag for _, _, _, _, _, _, _, _, _, _, tags in _ATTRACTIONS for tag in tags} | {
    tag for tags in _CITY_TAGS.values() for tag in tags
})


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

    await session.flush()
    return city_id_by_name

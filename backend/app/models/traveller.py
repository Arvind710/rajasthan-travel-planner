from enum import Enum
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, model_validator

T = TypeVar('T')

class Provenance(str, Enum):
    explicit = "explicit"
    inferred = "inferred"
    unknown = "unknown"

class Slot(BaseModel, Generic[T]):
    value: T | None = None
    status: Provenance = Provenance.unknown
    confidence: float | None = None

    @model_validator(mode='after')
    def check_slot_semantics(self) -> 'Slot[T]':
        if self.status == Provenance.inferred and self.confidence is None:
            raise ValueError("confidence must be provided when status is inferred")
        if self.status == Provenance.explicit and self.value is None:
            raise ValueError("value must be provided when status is explicit")
        if self.status == Provenance.unknown and self.value is not None:
            raise ValueError("value must not be provided when status is unknown")
        return self

class Interest(str, Enum):
    forts_palaces = "forts_palaces"
    desert_dunes = "desert_dunes"
    wildlife = "wildlife"
    food = "food"
    crafts_textiles = "crafts_textiles"
    spirituality_temples = "spirituality_temples"
    architecture_stepwells = "architecture_stepwells"
    photography = "photography"
    nightlife = "nightlife"
    wellness = "wellness"
    rural_life = "rural_life"

class BudgetStyle(str, Enum):
    backpacker = "backpacker"
    mid_range = "mid_range"
    premium = "premium"
    luxury = "luxury"
    mixed = "mixed"

class StayCharacter(str, Enum):
    haveli = "haveli"
    palace = "palace"
    boutique = "boutique"
    chain = "chain"
    hostel = "hostel"
    homestay = "homestay"
    desert_camp = "desert_camp"
    eco_lodge = "eco_lodge"
    # extension: found live (EV-P9-04 live eval, 2026-07-20) -- a real user
    # phrase ("boutique or heritage hotel") made the real Groq model return
    # "heritage" for `property_character`, which isn't `haveli` and isn't
    # any other existing value either; the JSON-repair retry didn't fix it
    # (same invalid value both attempts), so the trip FAILED on a schema
    # error a live user would actually hit. "Heritage hotel" is also a real,
    # architecture.md §3.1 D11-named category (IHHA -- Indian Heritage
    # Hotels Association) distinct from a haveli specifically, so this is a
    # genuine taxonomy gap, not a prompt-wording accident. Purely additive
    # (existing fixtures never used this value, so their recorded responses
    # are unaffected).
    heritage = "heritage"

class DietaryProfile(str, Enum):
    veg = "veg"
    non_veg = "non_veg"
    jain = "jain"
    vegan = "vegan"
    halal = "halal"
    gluten_free = "gluten_free"

class IntercityMode(str, Enum):
    private_car = "private_car"
    self_drive = "self_drive"
    train = "train"
    bus = "bus"
    flight = "flight"
    palace_on_wheels = "palace_on_wheels"

class PaceLevel(str, Enum):
    relaxed = "relaxed"
    balanced = "balanced"
    packed = "packed"

# §5.1
class TripFundamentals(BaseModel):
    travel_dates: Slot[str] = Slot()
    date_flexibility: Slot[int] = Slot()
    trip_duration: Slot[int] = Slot()
    origin: Slot[str] = Slot()
    entry_exit_prefs: Slot[str] = Slot()
    onward_travel: Slot[str] = Slot()

# §5.2
class PartyProfile(BaseModel):
    group_composition: Slot[str] = Slot()
    mobility: Slot[str] = Slot()
    health: Slot[str] = Slot()
    dietary: Slot[list[DietaryProfile]] = Slot()
    street_food_adventurousness: Slot[int] = Slot()
    languages: Slot[list[str]] = Slot()
    nationality: Slot[str] = Slot()
    solo_female_mode: Slot[bool] = Slot()
    special_occasion: Slot[str] = Slot()
    prior_experience: Slot[str] = Slot()

# §5.3
class BudgetProfile(BaseModel):
    total_budget: Slot[str] = Slot()
    budget_style: Slot[BudgetStyle] = Slot()
    splurge_priorities: Slot[list[str]] = Slot()
    comfort_bands: Slot[str] = Slot()
    payment_prefs: Slot[str] = Slot()

# §5.4
class TasteProfile(BaseModel):
    interest_weights: Slot[dict[Interest, int]] = Slot()
    iconic_offbeat_dial: Slot[int] = Slot()
    pace: Slot[PaceLevel] = Slot()
    crowd_tolerance: Slot[int] = Slot()
    luxury_authenticity_dial: Slot[int] = Slot()
    guided_independent: Slot[int] = Slot()
    morning_night: Slot[str] = Slot()
    shopping_interests: Slot[str] = Slot()
    photography_intent: Slot[str] = Slot()
    ethical_prefs: Slot[list[str]] = Slot()
    nightlife_style: Slot[str] = Slot()
    wellness: Slot[str] = Slot()

# §5.5
class AccommodationPrefs(BaseModel):
    property_character: Slot[list[StayCharacter]] = Slot()
    star_band: Slot[str] = Slot()
    must_have_amenities: Slot[list[str]] = Slot()
    location_pref: Slot[str] = Slot()
    one_splurge_night: Slot[bool] = Slot()
    desert_camp_pref: Slot[str] = Slot()

# §5.6
class TransportPrefs(BaseModel):
    intercity_mode: Slot[list[IntercityMode]] = Slot()
    max_drive_hours_per_day: Slot[int] = Slot()
    road_trip_appetite: Slot[str] = Slot()
    intracity_pref: Slot[str] = Slot()
    arrival_departure_buffers: Slot[str] = Slot()

# §5.7
class ContextualInputs(BaseModel):
    season_weather: Slot[str] = Slot()
    festival_calendar: Slot[list[str]] = Slot()
    monument_data: Slot[str] = Slot()
    wildlife_windows: Slot[str] = Slot()
    local_realities: Slot[str] = Slot()

class TravellerProfile(BaseModel):
    fundamentals: TripFundamentals = TripFundamentals()
    party: PartyProfile = PartyProfile()
    budget: BudgetProfile = BudgetProfile()
    taste: TasteProfile = TasteProfile()
    accommodation: AccommodationPrefs = AccommodationPrefs()
    transport: TransportPrefs = TransportPrefs()
    contextual: ContextualInputs = ContextualInputs()
    schema_version: Literal["1"] = "1"

from datetime import datetime
from enum import Enum

from pydantic import BaseModel


class VerificationStatus(str, Enum):
    verified = "verified"
    stale = "stale"
    unverified = "unverified"
    dead = "dead"

class Verification(BaseModel):
    status: VerificationStatus
    checked_at: datetime | None = None

class Link(BaseModel):
    label: str
    url: str

class NodeMeta(BaseModel):
    rationale: str | None = None
    links: list[Link] = []
    confidence: float | None = None
    verification: Verification | None = None
    kb_ids: list[str] = []

class TripAtAGlance(NodeMeta):
    route_map_url: str | None = None
    city_sequence: list[str] = []
    nights_per_city: list[int] = []
    trip_theme: str | None = None
    total_budget_estimate: str | None = None
    best_single_decision: str | None = None

class RejectedOption(BaseModel):
    option_name: str
    reason: str

class ReasoningLayer(NodeMeta):
    city_sequence_rationale: str | None = None
    rejected_options: list[RejectedOption] = []
    date_timing_rationale: str | None = None
    budget_pace_tradeoffs: str | None = None

class Activity(NodeMeta):
    name: str
    time_block: str
    duration: str | None = None
    ticket_price: str | None = None
    accessibility_notes: str | None = None
    meal_slots: list[str] = []
    fatigue_score: int | None = None
    # Phase 5: distinguishes a deliberately-reserved rest block (relaxed
    # pace / post-fatigue recovery morning -- never fillable) from a slot
    # that's merely empty because the itinerary packer ran out of KB
    # candidates (fillable by the Experiences Agent). Both render as
    # name == "Free time"; `protected` is what callers must actually gate on.
    is_free_block: bool = False
    protected: bool = False

class MealPick(NodeMeta):
    """Phase 5 Food & Dining Agent output for one meal slot on one day."""

    meal_slot: str  # breakfast | lunch | dinner | street_food
    restaurant_name: str
    cuisine: str | None = None
    price_band: str | None = None
    signature_dishes: list[str] = []
    dietary_confirmed: bool = False
    is_legendary_institution: bool = False

class Day(NodeMeta):
    day_number: int
    city_id: str | None = None
    theme: str | None = None
    activities: list[Activity] = []
    meals: list[MealPick] = []

class StayRecommendation(NodeMeta):
    city: str
    primary_stay: str
    nightly_rate: str | None = None
    cancellation_terms: str | None = None
    room_type_advice: str | None = None
    runner_up: str | None = None
    cheaper_alternative: str | None = None
    splurge_alternative: str | None = None
    neighbourhood_note: str | None = None
    check_in_logistics: str | None = None

class BookingChecklistItem(NodeMeta):
    task: str
    deadline: datetime | None = None

class TransportLeg(NodeMeta):
    mode: str
    operator: str | None = None
    travel_class: str | None = None
    duration: str | None = None
    cost: str | None = None
    booking_window_warning: str | None = None

class LogisticsDossier(NodeMeta):
    legs: list[TransportLeg] = []
    booking_checklist: list[BookingChecklistItem] = []
    car_with_driver_guidance: str | None = None
    # city name -> intra-city transport default note (metro/auto/Uber
    # availability etc., problem-statement §8.5).
    intracity_defaults: dict[str, str] = {}

class BudgetCategory(BaseModel):
    category: str
    amount: float
    notes: str | None = None

class BudgetLedger(NodeMeta):
    categories: list[BudgetCategory] = []
    total_estimated: float
    cash_vs_card_guidance: str | None = None
    levers_to_cut_or_upgrade: list[str] = []

class PracticalCompanion(NodeMeta):
    packing_list: list[str] = []
    weather_outlook: str | None = None
    sim_atms_tipping: str | None = None
    cultural_etiquette: str | None = None
    scam_warnings: list[str] = []
    safety_notes: str | None = None
    emergency_contacts: list[str] = []
    visa_steps: str | None = None
    key_phrases: list[str] = []

class Contingencies(NodeMeta):
    rain_day_alternates: list[str] = []
    delay_fallbacks: list[str] = []
    sick_day_slack: str | None = None

class PlanDocument(BaseModel):
    plan_version: int = 1
    at_a_glance: TripAtAGlance = TripAtAGlance()
    reasoning: ReasoningLayer = ReasoningLayer()
    days: list[Day] = []
    stays: list[StayRecommendation] = []
    logistics: LogisticsDossier = LogisticsDossier()
    ledger: BudgetLedger = BudgetLedger(total_estimated=0.0)
    practical: PracticalCompanion = PracticalCompanion()
    contingencies: Contingencies = Contingencies()

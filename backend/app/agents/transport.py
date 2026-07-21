"""Transport & Logistics Agent (Phase 5 §4.2, architecture.md §4.3).

Deterministic: for each leg, call `dal.transport.recommend_mode` (the D12
mode-rule matrix) and assemble specifics from the KB (named train services
with a booking-window warning, car-with-driver day-rate estimate,
scenic-route stop suggestions when road_trip_appetite is high, arrival/
departure buffers, a red-eye guard). Intra-city defaults per city. Builds
the deadline-ordered booking checklist (§8.5). One LLM call: the mode
trade-off prose per leg, grounded only in the matrix's own reasoning text.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any
from urllib.parse import quote_plus

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.schemas import TransportTradeoffsResult
from app.dal import discover as discover_dal
from app.dal import experiences as experiences_dal
from app.dal import transport as transport_dal
from app.dal.routing import RoadLeg, road_matrix_for
from app.llm.client import LLMGateway
from app.llm.types import ModelTier
from app.models.plan import Link, TransportLeg
from app.models.traveller import TravellerProfile
from app.orchestrator.whitelist import validate_candidate_id

# IRCTC's real-world Advance Reservation Period -- a stable domain constant
# (like itinerary.py's _HEAT_MONTHS), not a per-train KB fact, so stating it
# generically is not a hallucination.
_TRAIN_ARP_DAYS = 120
# The phase doc's own named example of a scarce, advance-only permit window.
_RANTHAMBORE_ZONE_WINDOW_DAYS = 90
_ROAD_TRIP_APPETITE_HIGH = {"high", "love it", "yes", "very high", "love long drives"}

# Per-city intra-city transport defaults -- no dedicated KB table exists yet
# for this (a real, documented gap); these are stable, generic facts about
# each city's transit options rather than an invented per-trip claim.
_INTRACITY_DEFAULTS: dict[str, str] = {
    "jaipur": "Metro (Pink Line) covers the old-city spine; autos and Uber/Ola are widely available.",
    "udaipur": "No metro; autos and Uber/Ola cover the city, but the old city core is best walked.",
    "jodhpur": "No metro; autos are the main mode, Uber/Ola coverage is patchy near the old city.",
    "jaisalmer": "Small enough to walk within the fort/old city; autos for anything further out.",
    "pushkar": "Walkable town centre; autos for the outskirts.",
    "ajmer": "No metro; autos/e-rickshaws are the mainstay, Ola/Uber have moderate coverage.",
    "bikaner": "No metro; autos and e-rickshaws cover the city; ride-hailing coverage is limited.",
    "kota": "No metro; autos, e-rickshaws and city buses; Ola/Uber available but patchy.",
    "mount_abu": "Compact hill town best walked; shared taxis/autos for the viewpoints and Guru Shikhar.",
    "bundi": "Walkable old town; autos for the outskirts and the railway station.",
    "chittorgarh": "No metro; autos/e-rickshaws in town, hire a vehicle for the hilltop fort circuit.",
    "bharatpur": "Autos/e-rickshaws in town; cycle-rickshaws and hired cycles are the norm inside Keoladeo park.",
    "alwar": "No metro; autos/e-rickshaws; hire a car for Sariska and Bhangarh day trips.",
    "mandawa": "Walkable haveli town; autos and hotel-arranged cars for the wider Shekhawati circuit.",
}
_INTRACITY_DEFAULT_FALLBACK = "No metro; rely on autos/e-rickshaws and hotel-arranged taxis -- confirm Uber/Ola coverage locally."


@dataclass
class LegPlan:
    origin_id: str
    origin_name: str
    destination_id: str
    destination_name: str
    departure_date: date
    recommended_mode: str | None
    veto_modes: list[str]
    reasoning: str
    road_hours: float | None
    scenic_stops: list[str]
    car_day_rate_note: str
    kb_leg_names: list[str] = field(default_factory=list)
    rental_source_url: str | None = None


def _profile_predicates(profile_frozen: TravellerProfile, hard_constraints: dict[str, Any]) -> dict[str, Any]:
    party_text = (profile_frozen.party.group_composition.value or "").lower()
    return {
        "budget": hard_constraints.get("budget_style") or "",
        "kids": any(k in party_text for k in ("child", "kid", "infant")),
    }


async def plan_leg(
    session: AsyncSession,
    *,
    origin_id: str,
    origin_name: str,
    destination_id: str,
    destination_name: str,
    departure_date: date,
    profile_frozen: TravellerProfile,
    hard_constraints: dict[str, Any],
    road_hours: dict[tuple[str, str], RoadLeg],
) -> LegPlan:
    leg_pattern = transport_dal.leg_pattern_for(origin_id, destination_id)
    rules = await transport_dal.mode_rules_for(session, leg_pattern)
    advice = transport_dal.recommend_mode(
        leg_pattern, _profile_predicates(profile_frozen, hard_constraints), departure_date.month, rules
    )

    leg = road_hours.get((origin_id, destination_id))

    scenic_stops: list[str] = []
    if (profile_frozen.transport.road_trip_appetite.value or "").lower() in _ROAD_TRIP_APPETITE_HIGH:
        scenic_stops = await transport_dal.scenic_stops_for(session, origin_id, destination_id)

    kb_legs = await transport_dal.legs_between(session, origin_id, destination_id)

    rentals = await transport_dal.rentals_for(session, destination_id)
    priced = next((r for r in rentals if r.get("day_rate_inr")), None)
    if priced:
        car_day_rate_note = f"Car-with-driver from our knowledge base: ~₹{priced['day_rate_inr']}/day ({priced['name']})."
    else:
        car_day_rate_note = (
            "No verified car-with-driver rate in our knowledge base for this leg yet -- typical Rajasthan "
            "day-rates run ₹2,500-4,000/day (unverified estimate; get 2-3 local quotes before booking)."
        )

    return LegPlan(
        origin_id=origin_id,
        origin_name=origin_name,
        destination_id=destination_id,
        destination_name=destination_name,
        departure_date=departure_date,
        recommended_mode=advice.recommended_mode,
        veto_modes=advice.veto_modes,
        reasoning=advice.reasoning,
        road_hours=leg.hours if leg else None,
        scenic_stops=scenic_stops,
        car_day_rate_note=car_day_rate_note,
        kb_leg_names=[leg_env.name for leg_env in kb_legs],
        rental_source_url=str(priced["source_url"]) if priced and priced.get("source_url") else None,
    )


def _leg_links(plan: LegPlan) -> list[Link]:
    """§8.5 needs a booking link per leg. Train booking has no per-trip deep
    link (IRCTC search requires a live session, not a stable URL) -- a
    functional, honestly-generic search entry point, the same convention
    app/agents/stays.py already uses for its OTA link. Car-with-driver uses
    the actual KB rental operator's `source_url` when we have one."""
    mode = plan.recommended_mode or "car_with_driver"
    if mode == "train":
        return [Link(label="Search trains on IRCTC", url="https://www.irctc.co.in/nget/train-search")]
    if mode in ("car_with_driver", "self_drive"):
        if plan.rental_source_url:
            return [Link(label="Verified operator", url=plan.rental_source_url)]
        query = quote_plus(f"car with driver {plan.origin_name} to {plan.destination_name} Rajasthan")
        return [Link(label="Search car-with-driver operators", url=f"https://www.google.com/search?q={query}")]
    if mode == "flight":
        query = quote_plus(f"flights {plan.origin_name} to {plan.destination_name}")
        return [Link(label="Search flights", url=f"https://www.google.com/search?q={query}")]
    return []


def _arrival_departure_buffer_note(profile_frozen: TravellerProfile) -> str:
    stated = profile_frozen.transport.arrival_departure_buffers.value
    if stated:
        return str(stated)
    return "Build in a 2-3h buffer before onward connections (flights/trains) and 30-45min for intra-city transfers to/from stations."


_RED_EYE_GUARD_NOTE = (
    "Avoid booking red-eye (post-10pm / pre-5am) flights or trains where possible -- fatigue compounds with the "
    "next day's plans. If one is unavoidable, we treat the following morning as a lighter/recovery slot."
)


def build_leg_document(plan: LegPlan) -> TransportLeg:
    warnings = []
    if plan.recommended_mode == "train":
        warnings.append(
            f"IRCTC opens booking {_TRAIN_ARP_DAYS} days before travel -- book as soon as the window opens for best availability."
        )
    if plan.veto_modes:
        warnings.append(f"Avoid: {', '.join(plan.veto_modes)}.")
    if plan.scenic_stops:
        warnings.append(f"Scenic stop suggestions en route: {', '.join(plan.scenic_stops)}.")
    return TransportLeg(
        mode=plan.recommended_mode or "car_with_driver",
        operator=", ".join(plan.kb_leg_names) if plan.kb_leg_names else None,
        duration=f"{plan.road_hours:.1f}h by road" if plan.road_hours is not None else None,
        cost=plan.car_day_rate_note if (plan.recommended_mode or "car_with_driver") in ("car_with_driver", "self_drive") else None,
        booking_window_warning="; ".join(warnings) if warnings else None,
        rationale=plan.reasoning or None,
        links=_leg_links(plan),
    )


def build_booking_checklist(
    leg_plans: list[LegPlan],
    experience_windows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """§8.5: every bookable item gets a `book_by` date, sorted ascending.
    Returns plain {"task", "book_by" (ISO date string or None), "kb_id"}
    dicts -- the same shape app/agents/experiences.py's own checklist
    entries use -- so app/agents/composer.py's dedupe-by-kb_id can actually
    match this stage's coarse experience-booking-window estimate against
    Experiences' later, more precise one for the SAME KB entity (a
    `BookingChecklistItem` pydantic round-trip here would silently drop
    `kb_id`, since that model has no such field, breaking the dedupe).
    `experience_windows` is a list of {"task", "book_by": date, "kb_id"}
    entries the caller has already resolved (train-adjacent scarce-slot
    bookings like Ranthambore zones / hot-air-balloon slots -- see
    app/agents/experiences.py for the more precise, day-scheduled version of
    the same mechanism). Train/car-with-driver legs have no single KB entity
    they're "about", so their `kb_id` is None -- never deduped against
    anything."""
    items: list[dict[str, Any]] = []
    for plan in leg_plans:
        if plan.recommended_mode == "train":
            book_by = plan.departure_date - timedelta(days=_TRAIN_ARP_DAYS)
            items.append({
                "task": f"Book train: {plan.origin_name} -> {plan.destination_name}",
                "book_by": book_by,
                "kb_id": None,
            })
        elif (plan.recommended_mode or "car_with_driver") in ("car_with_driver", "self_drive"):
            book_by = plan.departure_date - timedelta(days=7)
            items.append({
                "task": f"Confirm car-with-driver: {plan.origin_name} -> {plan.destination_name}",
                "book_by": book_by,
                "kb_id": None,
            })
    for entry in experience_windows:
        items.append({"task": entry["task"], "book_by": entry["book_by"], "kb_id": entry.get("kb_id")})

    items.sort(key=lambda i: i["book_by"] or date.max)
    return [{"task": i["task"], "book_by": i["book_by"].isoformat(), "kb_id": i["kb_id"]} for i in items]


async def scan_experience_booking_windows(
    session: AsyncSession, city_sequence: list[tuple[str, str, date]]
) -> list[dict[str, Any]]:
    """A city-level estimate of scarce, advance-only experience bookings
    (Ranthambore-style safari zones, hot-air-balloon slots) sourced from
    `Experience.booking_window_days`, using each city's first visit-day as
    the reference date. This is Transport's coarse, trip-wide pass (§4.2
    explicitly names Ranthambore/balloon as its checklist responsibility);
    the Experiences Agent (§4.4) later refines the exact date once it
    actually schedules the specific activity, replacing this estimate."""
    out: list[dict[str, Any]] = []
    for city_id, city_name, first_day in city_sequence:
        experiences = await experiences_dal.search(session, city_id)
        for exp in experiences:
            window = (exp.extra or {}).get("booking_window_days")
            if not window:
                continue
            book_by = first_day - timedelta(days=int(window))
            out.append({"task": f"Book {exp.name} ({city_name})", "book_by": book_by, "kb_id": exp.id})
    return out


async def plan_arrival_leg(
    session: AsyncSession,
    *,
    origin_str: str,
    first_city_id: str,
    first_city_name: str,
    start_date: date,
    profile_frozen: TravellerProfile,
    hard_constraints: dict[str, Any],
) -> LegPlan | None:
    """Item #2: the "getting there" hop from the traveller's home origin to the
    first Rajasthan city. Returns a leg ONLY when the origin resolves to a
    known gateway AND the KB actually has logistics for that hop (a road-matrix
    row or a named transport service). No grounded data -> None, and the caller
    simply omits it: we never fabricate an arrival leg (the no-invented-facts
    rule is exactly why this gap existed)."""
    if not origin_str:
        return None
    gateway_city = await discover_dal.resolve_gateway(session, origin_str)
    if gateway_city is None or gateway_city.id == first_city_id:
        return None
    road_hours = await road_matrix_for(session, [gateway_city.id, first_city_id])
    kb_legs = await transport_dal.legs_between(session, gateway_city.id, first_city_id)
    if (gateway_city.id, first_city_id) not in road_hours and not kb_legs:
        return None
    return await plan_leg(
        session,
        origin_id=gateway_city.id,
        origin_name=gateway_city.name,
        destination_id=first_city_id,
        destination_name=first_city_name,
        departure_date=start_date,
        profile_frozen=profile_frozen,
        hard_constraints=hard_constraints,
        road_hours=road_hours,
    )


async def justify_tradeoffs(
    gateway: LLMGateway, *, trip_id: str, leg_plans: list[LegPlan]
) -> tuple[dict[str, str], int]:
    """LLM step: mode trade-off prose per leg, grounded only in the
    deterministic matrix's own reasoning field -- never asked to compare
    modes the matrix didn't already reason about."""
    if not leg_plans:
        return {}, 0
    payload = {
        "legs": [
            {
                "leg": f"{p.origin_name} -> {p.destination_name}",
                "recommended_mode": p.recommended_mode,
                "veto_modes": p.veto_modes,
                "reasoning": p.reasoning,
                "road_hours": p.road_hours,
            }
            for p in leg_plans
        ]
    }
    result = await gateway.call(
        agent="transport",
        prompt_id="tradeoffs",
        payload=payload,
        output_schema=TransportTradeoffsResult,
        tier=ModelTier.GROQ_70B,
        max_output_tokens=800,
        trip_id=trip_id,
    )
    whitelist = [f"{p.origin_name} -> {p.destination_name}" for p in leg_plans]
    prose_by_leg: dict[str, str] = {}
    for lt in result.data.legs:
        leg_key = validate_candidate_id(lt.leg, whitelist, deterministic_fallback=whitelist[0], agent="transport", trip_id=trip_id)
        prose_by_leg[leg_key] = lt.tradeoff_prose
    return prose_by_leg, result.prompt_tokens + result.completion_tokens


async def build_transport_section(
    session: AsyncSession,
    gateway: LLMGateway,
    *,
    trip_id: str,
    city_sequence: list[tuple[str, str, int]],  # (city_id, city_name, nights)
    start_date: date,
    profile_frozen: TravellerProfile,
    hard_constraints: dict[str, Any],
    road_hours: dict[tuple[str, str], RoadLeg],
) -> tuple[list[TransportLeg], list[dict[str, Any]], dict[str, str], int]:
    """Returns (legs, booking_checklist, intracity_defaults, tokens_spent).
    `booking_checklist` entries are plain dicts ({"task", "book_by", "kb_id"}
    -- see build_booking_checklist's docstring for why)."""
    # Compute each city's arrival date and each inter-city leg's departure date.
    arrival_by_city: dict[str, date] = {}
    cur = start_date
    for city_id, _name, nights in city_sequence:
        arrival_by_city[city_id] = cur
        cur = cur + timedelta(days=max(nights, 1))

    leg_plans: list[LegPlan] = []

    # Item #2: the arrival hop from the traveller's home origin to the first
    # city, prepended so it reads first and is trade-off-justified like any
    # other leg. Omitted entirely when the origin isn't a known gateway or the
    # KB has no logistics for it (never fabricated).
    if city_sequence:
        first_id, first_name, _first_nights = city_sequence[0]
        arrival_plan = await plan_arrival_leg(
            session,
            origin_str=(profile_frozen.fundamentals.origin.value or "").strip(),
            first_city_id=first_id,
            first_city_name=first_name,
            start_date=start_date,
            profile_frozen=profile_frozen,
            hard_constraints=hard_constraints,
        )
        if arrival_plan is not None:
            leg_plans.append(arrival_plan)

    for (o_id, o_name, _n1), (d_id, d_name, _n2) in zip(city_sequence, city_sequence[1:], strict=False):
        departure_date = arrival_by_city[d_id]
        leg_plans.append(
            await plan_leg(
                session,
                origin_id=o_id,
                origin_name=o_name,
                destination_id=d_id,
                destination_name=d_name,
                departure_date=departure_date,
                profile_frozen=profile_frozen,
                hard_constraints=hard_constraints,
                road_hours=road_hours,
            )
        )

    prose_by_leg, tokens = await justify_tradeoffs(gateway, trip_id=trip_id, leg_plans=leg_plans)

    legs: list[TransportLeg] = []
    for plan in leg_plans:
        doc = build_leg_document(plan)
        leg_key = f"{plan.origin_name} -> {plan.destination_name}"
        if leg_key in prose_by_leg:
            doc.rationale = prose_by_leg[leg_key]
        legs.append(doc)

    experience_windows = await scan_experience_booking_windows(
        session, [(cid, name, arrival_by_city[cid]) for cid, name, _n in city_sequence]
    )
    checklist = build_booking_checklist(leg_plans, experience_windows)

    # Within-city transport now lives in the KB (practical_intel "Getting
    # around" rows); fall back to the in-code note only if a city has no row.
    intracity_defaults: dict[str, str] = {}
    for cid, name, _n in city_sequence:
        note = await transport_dal.intracity_note_for(session, cid)
        intracity_defaults[name] = note or _INTRACITY_DEFAULTS.get(cid, _INTRACITY_DEFAULT_FALLBACK)

    return legs, checklist, intracity_defaults, tokens


_POW_KEYWORDS = ("palace on wheels",)
_POW_MIN_DAYS = 7  # the real circuit runs a fixed ~7-8 day loop, no shortened version exists


def check_palace_on_wheels_feasibility(message: str | None, trip_duration: int | None) -> str | None:
    """EC-J-08: "Palace on Wheels" is a fixed ~7-day circuit -- it doesn't
    have a shortened version, so an explicit request against a shorter trip
    is honestly infeasible, with a real substitute offered (never a
    fictional shortened version, INV-1). Returns `None` when not requested,
    or when the trip is long enough for it to genuinely work."""
    if not message or trip_duration is None:
        return None
    if not any(k in message.lower() for k in _POW_KEYWORDS):
        return None
    if trip_duration >= _POW_MIN_DAYS:
        return None
    return (
        f"Palace on Wheels runs a fixed ~{_POW_MIN_DAYS}-day circuit with no shortened version -- it won't fit a "
        f"{trip_duration}-day trip. Closer to the heritage-rail feel within your dates: heritage palace hotels plus "
        "one or two first-class train legs between the cities on this itinerary."
    )


def car_with_driver_guidance(profile_frozen: TravellerProfile) -> str:
    return (
        f"{_arrival_departure_buffer_note(profile_frozen)} {_RED_EYE_GUARD_NOTE} "
        "Typical car-with-driver day rates include the car, fuel and the driver's day allowance -- "
        "tipping (~₹200-300/day) is customary but not included; verified operators are preferred over "
        "roadside touts."
    )

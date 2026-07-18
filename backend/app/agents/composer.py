"""Composer v2 (Phase 4 §4.6 + Phase 5 §4.1-§4.9, architecture.md §4.3).

Assembles the full `PlanDocument` from what's already on the blackboard --
templating + structure, no new facts invented here. By the time this runs,
every §8.1-8.8 section has a real producer: stays/transport (Accommodation/
Transport Agents), food/experiences (ride along inside `days[]`), ledger
(Budget Agent, §4.6), Practical Companion/Contingencies (this module, from
Local Intelligence's real per-trip data plus stable, non-entity-specific
domain facts -- e.g. India's real national emergency numbers, the generic
e-Visa process -- which is not a hallucination risk the same way inventing a
specific hotel/price would be, since it names no KB entity). Verification
results (§4.8) are stamped onto `NodeMeta.verification` here; Taste Critic
`quality_flags` (§4.7) surface in the reasoning layer, visibly, per EC-F-11.
"""

from datetime import datetime, timezone
from typing import Any

from app.agents import transport as transport_agent
from app.agents.dateutil_ import resolve_start_date
from app.agents.schemas import ComposerPolishResult
from app.llm.client import LLMGateway
from app.llm.types import ModelTier
from app.models.plan import (
    BookingChecklistItem,
    BudgetLedger,
    Contingencies,
    Day,
    LogisticsDossier,
    NodeMeta,
    PlanDocument,
    PracticalCompanion,
    ReasoningLayer,
    RejectedOption,
    StayRecommendation,
    TransportLeg,
    TripAtAGlance,
    Verification,
    VerificationStatus,
)
from app.models.traveller import TravellerProfile
from app.orchestrator.blackboard import Blackboard

_HEAT_MONTHS = {4, 5, 6}
_MONSOON_MONTHS = {7, 8, 9}
_FOG_MONTHS = {12, 1}
_NO_CONTENT_NOTE = "No cities/legs on this trip to report here."


def _parse_book_by(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _booking_checklist(bb: Blackboard) -> list[BookingChecklistItem]:
    """§8.5: deadline-ordered, de-duplicated by `kb_id` -- Transport's
    coarse per-city estimate is superseded by Experiences' more precise,
    actually-scheduled-day entry for the same KB entity (Experiences runs
    later in SECTION_BUILD_DOMAINS, so its entry is appended after
    Transport's and wins the dedupe)."""
    by_kb_id: dict[str, dict] = {}
    unkeyed: list[dict] = []
    for entry in bb.booking_checklist:
        kb_id = entry.get("kb_id")
        if kb_id:
            by_kb_id[kb_id] = entry
        else:
            unkeyed.append(entry)
    items = [
        BookingChecklistItem(task=e["task"], deadline=_parse_book_by(e.get("book_by")))
        for e in [*unkeyed, *by_kb_id.values()]
    ]
    items.sort(key=lambda i: i.deadline or datetime.max.replace(tzinfo=timezone.utc))
    return items


_VERIFY_STATUS_MAP = {
    "verified": VerificationStatus.verified,
    "redirected": VerificationStatus.stale,
    "unknown": VerificationStatus.unverified,
    "unverified": VerificationStatus.unverified,
    "dead": VerificationStatus.dead,
}


def _apply_verification(items: list[NodeMeta], prefix: str, bb: Blackboard) -> None:
    """Phase 5 §4.8: stamps `NodeMeta.verification` from VERIFY's
    `bb.verification["node_status"]` (keyed `"<prefix>:<index>"`, the same
    index VERIFY iterated `bb.candidates[prefix]` in -- unchanged since,
    so the indices still line up)."""
    node_status: dict[str, Any] = (bb.verification or {}).get("node_status", {})
    for i, item in enumerate(items):
        status = node_status.get(f"{prefix}:{i}")
        if status is None:
            continue
        checked_at = datetime.fromisoformat(status["checked_at"]) if status.get("checked_at") else None
        item.verification = Verification(
            status=_VERIFY_STATUS_MAP.get(status["status"], VerificationStatus.unverified), checked_at=checked_at
        )


def _stays(bb: Blackboard, city_sequence: list[str]) -> list[StayRecommendation]:
    stays_data = bb.candidates.get("stays", [])
    if stays_data:
        recs = [StayRecommendation.model_validate(s) for s in stays_data]
        _apply_verification(list(recs), "stays", bb)
        return recs
    return [StayRecommendation(city=c, primary_stay="No stay found in the knowledge base for this city", rationale=_NO_CONTENT_NOTE, confidence=0.0) for c in city_sequence]


def _logistics(bb: Blackboard) -> LogisticsDossier:
    legs_data = bb.candidates.get("transport", [])
    if not legs_data:
        return LogisticsDossier(rationale=_NO_CONTENT_NOTE, booking_checklist=_booking_checklist(bb))
    legs = [TransportLeg.model_validate(leg) for leg in legs_data]
    _apply_verification(list(legs), "transport", bb)
    car_guidance = transport_agent.car_with_driver_guidance(bb.profile_frozen) if bb.profile_frozen else None
    return LogisticsDossier(
        legs=legs,
        booking_checklist=_booking_checklist(bb),
        car_with_driver_guidance=car_guidance,
        intracity_defaults=bb.transport_intracity_defaults,
    )


# --- Practical Companion (§8.7) -----------------------------------------------

_BASE_PACKING = [
    "Comfortable, broken-in walking shoes",
    "Reusable water bottle",
    "Sunscreen (SPF 30+) and sunglasses",
    "Light layers -- desert-region temperature swings are large morning to midday",
    "A basic first-aid kit and any personal medication",
]
_HEAT_PACKING = ["Light, breathable cotton clothing", "A wide-brimmed hat", "Oral rehydration/electrolyte sachets"]
_MONSOON_PACKING = ["A compact umbrella or light raincoat", "Quick-dry clothing", "A dry-bag/ziplock for electronics"]
_FOG_PACKING = ["A warm layer for early mornings and evenings -- desert nights get cold even when days are mild"]
_TEMPLE_PACKING = ["Modest clothing covering shoulders and knees, for temple visits"]
_DESERT_PACKING = ["A scarf or bandana for dust", "Closed-toe shoes for camel/desert-safari walks"]
_KIDS_PACKING = ["Kid-friendly snacks and entertainment for the longer drive legs"]

_SIM_ATM_TIPPING_NOTE = (
    "Prepaid Indian SIMs (Airtel/Jio/Vodafone) need passport + photo at any authorized outlet, or an eSIM booked "
    "online before arrival; airport counters are the easiest first stop. ATMs are widely available in every city on "
    "this route; card/UPI (Google Pay-style QR) is common in town, cash is safer for autos, tips, and rural stops. "
    "Tipping ~10% at sit-down restaurants if service isn't already included; ₹50-100/day is customary for a "
    "dedicated driver or guide."
)
_CULTURAL_ETIQUETTE_NOTE = (
    "Dress modestly (shoulders/knees covered) at temples and forts with active shrines; remove shoes before entering "
    "temple interiors; ask before photographing people, and expect some monuments to charge a separate camera fee; "
    "use your right hand for eating/giving-receiving where possible; a namaste (palms together) is a warm, safe "
    "greeting."
)
_EMERGENCY_CONTACTS = [
    "All-in-one emergency (police/fire/medical): 112",
    "Police: 100",
    "Tourist helpline (Ministry of Tourism, 24x7, multilingual): 1363",
    "Women's helpline: 1091",
]
_KEY_PHRASES = [
    "Namaste -- hello / greetings",
    "Dhanyavaad / Shukriya -- thank you",
    "Kitna hai? -- how much is this?",
    "Paani -- water",
    "Kripya -- please",
    "Haan / Nahi -- yes / no",
]
_VISA_NOTE = (
    "Most nationalities can apply for an Indian e-Visa online (indianvisaonline.gov.in) at least a few days before "
    "arrival -- check your specific nationality's eligibility and processing time well ahead."
)


def _activity_names(days: list[Day]) -> set[str]:
    return {a.name.lower() for d in days for a in d.activities}


def _packing_list(days: list[Day], month: int | None, party_text: str) -> list[str]:
    items = list(_BASE_PACKING)
    if month in _HEAT_MONTHS:
        items += _HEAT_PACKING
    if month in _MONSOON_MONTHS:
        items += _MONSOON_PACKING
    if month in _FOG_MONTHS:
        items += _FOG_PACKING
    names_blob = " ".join(_activity_names(days))
    if any(k in names_blob for k in ("temple", "mandir")):
        items += _TEMPLE_PACKING
    if any(k in names_blob for k in ("desert", "dune", "camel", "safari")):
        items += _DESERT_PACKING
    if any(k in party_text.lower() for k in ("child", "kid", "infant")):
        items += _KIDS_PACKING
    return items


def _is_international(profile_frozen: TravellerProfile | None) -> bool:
    if profile_frozen is None:
        return False
    nationality = (profile_frozen.party.nationality.value or "").strip().lower()
    origin = (profile_frozen.fundamentals.origin.value or "").strip().lower()
    if nationality and nationality not in ("indian", "india", "nri"):
        return True
    return bool(origin) and "india" not in origin


def _practical(bb: Blackboard, days: list[Day], month: int | None) -> PracticalCompanion:
    lc = bb.local_context or {}
    scam_warnings = [note for notes in (lc.get("scam_notes") or {}).values() for note in notes]
    weather_parts = list((lc.get("climate_advisories") or {}).values())
    solo_notes = list(lc.get("solo_female_notes") or [])
    party_text = bb.profile_frozen.party.group_composition.value or "" if bb.profile_frozen else ""

    safety_parts = solo_notes or []
    safety_parts = [*safety_parts, "Keep a photo/scan of your passport and any visa separate from the original."]

    return PracticalCompanion(
        packing_list=_packing_list(days, month, party_text),
        weather_outlook="; ".join(weather_parts) if weather_parts else "No unusual seasonal advisories for this window.",
        sim_atms_tipping=_SIM_ATM_TIPPING_NOTE,
        cultural_etiquette=_CULTURAL_ETIQUETTE_NOTE,
        scam_warnings=scam_warnings,
        safety_notes="; ".join(safety_parts),
        emergency_contacts=list(_EMERGENCY_CONTACTS),
        visa_steps=_VISA_NOTE if _is_international(bb.profile_frozen) else None,
        key_phrases=list(_KEY_PHRASES),
        rationale="Weather/scam/safety notes are route-specific (Local Intelligence Agent); packing/etiquette/emergency/phrase content is stable, non-entity-specific domain guidance.",
    )


# --- Contingencies (§8.8) -------------------------------------------------------


def _has_train_leg(legs: list[TransportLeg]) -> bool:
    return any(leg.mode == "train" for leg in legs)


def _recovery_day_count(bb: Blackboard) -> int:
    return sum(1 for d in bb.itinerary_working if d.get("is_recovery"))


def _contingencies(bb: Blackboard, legs: list[TransportLeg], month: int | None) -> Contingencies:
    lc = bb.local_context or {}
    closures = lc.get("park_closures") or []
    conflicts = [f for f in (lc.get("festivals") or []) if f.get("kind") == "conflict"]

    rain_day = [
        f"{c['park_name']} is closed in month(s) {c['closed_months']} during your window -- plan an alternate day here."
        for c in closures
    ]
    rain_day += [f["note"] for f in conflicts]
    if month in _MONSOON_MONTHS:
        rain_day.append(
            "Indoor-friendly swaps for a rained-out block: havelis, museums, and palace interiors on this "
            "itinerary all work as rain-day alternates for an outdoor slot."
        )

    delay_fallbacks = ["If a site turns out closed on arrival (holiday closures aren't always predictable), ask your hotel concierge for a same-day alternate nearby -- don't let it eat the rest of the day."]
    if _has_train_leg(legs):
        delay_fallbacks.append(
            "If a train is delayed: check live status on the IRCTC/NTES app, keep the next fixed commitment (hotel "
            "check-in, a booked slot) informed, and hold a backup car-with-driver option for that leg."
        )
    if month in _HEAT_MONTHS:
        delay_fallbacks.append(
            "If midday heat runs worse than expected: shift outdoor blocks earlier/later and treat 12-4pm as "
            "indoor/rest time, same logic the itinerary's heat rule already applies."
        )

    recovery_days = _recovery_day_count(bb)
    sick_day_slack = (
        f"{recovery_days} day(s) in this itinerary are already lighter-paced recovery days -- the natural place to "
        "absorb a sick or low-energy day without reshuffling the whole trip."
        if recovery_days
        else "This itinerary has no dedicated recovery day -- if you need to rest a day, the last day in any city is "
        "the easiest one to trim (fewest downstream dependencies)."
    )

    return Contingencies(
        rain_day_alternates=rain_day,
        delay_fallbacks=delay_fallbacks,
        sick_day_slack=sick_day_slack,
        rationale="Park-closure/festival-conflict content is route-specific (Local Intelligence Agent); delay/heat/sick-day guidance is stable domain guidance applied to this itinerary's actual legs/dates.",
    )


# --- reasoning-layer quality/degradation surfacing ------------------------------


def _quality_notes(bb: Blackboard) -> list[str]:
    notes = list(bb.quality_flags)
    if bb.error and bb.error.get("state") == "CRITIC_LOOP":
        notes.append(f"Quality review was skipped this run ({bb.error.get('reason')}) -- plan is unreviewed.")
    if bb.verification and bb.verification.get("coverage_pct", 100.0) < 100.0:
        notes.append(f"Link verification covered {bb.verification['coverage_pct']}% of links within its time budget; the rest are flagged unverified, not blocked.")
    arbitration = bb.candidates.get("budget_arbitration") or []
    notes.extend(arbitration)
    return notes


def assemble(bb: Blackboard) -> PlanDocument:
    """Pure code: no LLM call here. Every entity reference already carries
    `kb_ids` from the deterministic Phase 4/5 agents."""
    route = bb.route or {}
    city_sequence: list[str] = route.get("city_sequence", [])
    nights_map: dict[str, int] = route.get("nights_per_city", {})
    month = resolve_start_date(bb.hard_constraints).month if bb.hard_constraints else None

    days_data = bb.candidates.get("itinerary", [])
    days = [Day.model_validate(d) for d in days_data]

    all_kb_ids = sorted({kid for d in days for kid in d.kb_ids})

    ledger = BudgetLedger.model_validate(bb.ledger) if bb.ledger else BudgetLedger(total_estimated=0.0, rationale=_NO_CONTENT_NOTE)
    total_budget_estimate = f"₹{ledger.total_estimated:,.0f} estimated" if ledger.total_estimated else None

    at_a_glance = TripAtAGlance(
        city_sequence=city_sequence,
        nights_per_city=[nights_map.get(c, 0) for c in city_sequence],
        total_budget_estimate=total_budget_estimate,
        kb_ids=all_kb_ids,
    )

    rejected_options = []
    for line in route.get("rejected", []):
        if ":" in line:
            name, reason = line.split(":", 1)
            rejected_options.append(RejectedOption(option_name=name.strip(), reason=reason.strip()))
        else:
            rejected_options.append(RejectedOption(option_name=line, reason=""))

    # EC-J-01: a seasonal hard warning (e.g. a May desert-heat warning) raised
    # during CLARIFY -- and Local Intelligence's own route-aware
    # reinforcement of the same warning, already folded into
    # bb.contextual_warnings by SectionBuildHandler._build_local_intel --
    # must persist prominently in the plan itself, not just as a transient
    # SSE notice the user could have missed. Festival alignment (§8.2:
    # "why these dates/timings... festival alignment") rides along here too.
    warning_lines = list(bb.contextual_warnings)
    lc = bb.local_context or {}
    warning_lines += [f["note"] for f in (lc.get("festivals") or [])]
    date_timing_rationale = "; ".join(warning_lines) if warning_lines else None

    quality_notes = _quality_notes(bb)
    reasoning = ReasoningLayer(
        city_sequence_rationale=route.get("why"),
        rejected_options=rejected_options,
        date_timing_rationale=date_timing_rationale,
        budget_pace_tradeoffs="; ".join(quality_notes) if quality_notes else ledger.rationale,
    )

    logistics = _logistics(bb)
    plan = PlanDocument(
        plan_version=(bb.draft_plan.plan_version + 1) if bb.draft_plan else 1,
        at_a_glance=at_a_glance,
        reasoning=reasoning,
        days=days,
        stays=_stays(bb, city_sequence),
        logistics=logistics,
        ledger=ledger,
        practical=_practical(bb, days, month),
        contingencies=_contingencies(bb, logistics.legs, month),
    )
    return plan


async def polish(
    gateway: LLMGateway, *, trip_id: str, plan: PlanDocument
) -> tuple[PlanDocument, int]:
    """The one LLM call this phase makes in Composer: tone pass on the
    at-a-glance headline + reasoning intro. Never touches days[] (already
    narrated by the Itinerary Agent) or any other section."""
    payload = {
        "city_sequence": plan.at_a_glance.city_sequence,
        "nights_per_city": plan.at_a_glance.nights_per_city,
        "routing_why": plan.reasoning.city_sequence_rationale,
        "rejected_options": [r.model_dump() for r in plan.reasoning.rejected_options],
        "day_themes": [d.theme for d in plan.days if d.theme],
    }
    result = await gateway.call(
        agent="compose",
        prompt_id="section",
        payload=payload,
        output_schema=ComposerPolishResult,
        tier=ModelTier.GROQ_70B,
        max_output_tokens=500,
        trip_id=trip_id,
    )
    plan.at_a_glance.trip_theme = result.data.trip_theme
    plan.at_a_glance.best_single_decision = result.data.best_single_decision
    intro = result.data.reasoning_intro
    plan.reasoning.city_sequence_rationale = (
        f"{intro}\n\n{plan.reasoning.city_sequence_rationale}" if plan.reasoning.city_sequence_rationale else intro
    )
    return plan, result.prompt_tokens + result.completion_tokens

"""Clarification Agent (Phase 4 §4.2, architecture.md §4.3).

Deterministic core: rank unknown/low-confidence slots (+ unresolved tensions)
by plan-sensitivity, pick the top few, apply persona defaults for "you
decide". LLM step only phrases the selected slots as friendly questions --
it never chooses *which* slots to ask about.
"""

import re
from dataclasses import dataclass, field
from typing import Any

import dateparser

from app.agents.clarify_weights import (
    INFERRED_CONFIDENCE_THRESHOLD,
    ROUND1_MAX_QUESTIONS,
    ROUND2_INFO_VALUE_THRESHOLD,
    ROUND2_MAX_QUESTIONS,
    flat_slot_paths,
    get_by_path,
    tie_break_rank,
)
from app.agents.schemas import ClarifyPhraseResult
from app.llm.client import LLMGateway
from app.llm.types import ModelTier
from app.models.traveller import (
    BudgetStyle,
    IntercityMode,
    Interest,
    PaceLevel,
    Provenance,
    Slot,
    StayCharacter,
    TravellerProfile,
)
from app.orchestrator.blackboard import DefaultApplied, Question, Tension

_YOU_DECIDE_RE = re.compile(r"\byou decide\b", re.IGNORECASE)


def is_you_decide(message: str) -> bool:
    """A short whole-message "you decide" (allowing minor filler like
    "please"/"just decide"). A longer free-text reply that happens to
    mention the phrase mid-sentence is instead handled as ordinary text by
    the intent re-extraction pass -- any slot it can't fill stays unknown and
    simply resurfaces as a round-2 candidate."""
    stripped = message.strip().lower()
    if not stripped:
        return False
    if stripped in {"you decide", "your call", "whatever you think", "up to you", "you choose"}:
        return True
    return len(stripped.split()) <= 5 and bool(_YOU_DECIDE_RE.search(stripped))


def _get_slot(profile: TravellerProfile, path: str) -> Slot[Any]:
    group_name, field_name = path.split(".", 1)
    group = getattr(profile, group_name)
    return getattr(group, field_name)


def _set_slot(profile: TravellerProfile, path: str, value: Any, status: Provenance, confidence: float | None) -> None:
    group_name, field_name = path.split(".", 1)
    group = getattr(profile, group_name)
    setattr(group, field_name, Slot(value=value, status=status, confidence=confidence))


def _info_value(slot: Slot[Any], weight: int) -> float:
    if slot.status == Provenance.unknown:
        return float(weight)
    if slot.status == Provenance.inferred:
        confidence = slot.confidence if slot.confidence is not None else 0.0
        if confidence < INFERRED_CONFIDENCE_THRESHOLD:
            return weight * (1.0 - confidence)
        return 0.0
    return 0.0  # explicit -> never re-ask (problem statement §6.2)


@dataclass
class SelectedSlot:
    slot_path: str
    info_value: float
    weight: int
    impacts: list[str]
    quick_options: list[str] = field(default_factory=list)
    reason: str = "unknown"  # "unknown" | "low_confidence" | "tension"
    tension: Tension | None = None


def rank_candidates(
    profile: TravellerProfile,
    tensions: list[Tension],
    already_asked: set[str],
) -> list[SelectedSlot]:
    """Every candidate worth a question, sorted by info_value desc. Tensions
    are always weight-10 (a contradiction must be resolved -- it blocks
    scoring/pruning outright) and always outrank plain unknowns of equal
    weight since resolving them can also resolve the slots involved."""
    candidates: list[SelectedSlot] = []

    for tension in tensions:
        if tension.resolved or tension.id in already_asked:
            continue
        candidates.append(
            SelectedSlot(
                slot_path=f"tension:{tension.id}",
                info_value=10.0,
                weight=10,
                impacts=["tension_resolution"],
                reason="tension",
                tension=tension,
            )
        )

    for path in flat_slot_paths():
        if path in already_asked:
            continue
        sensitivity = get_by_path(path)
        assert sensitivity is not None
        slot = _get_slot(profile, path)
        iv = _info_value(slot, sensitivity.weight)
        if iv <= 0:
            continue
        candidates.append(
            SelectedSlot(
                slot_path=path,
                info_value=iv,
                weight=sensitivity.weight,
                impacts=list(sensitivity.impacts),
                quick_options=list(sensitivity.quick_options),
                reason="unknown" if slot.status == Provenance.unknown else "low_confidence",
            )
        )

    # Descending info_value; ties broken by the spec's own worked-example
    # priority order (never incidental dict-iteration order) -- see
    # clarify_weights.tie_break_rank's docstring.
    candidates.sort(key=lambda c: (-c.info_value, tie_break_rank(c.slot_path)))
    return candidates


def select_for_round(
    profile: TravellerProfile,
    tensions: list[Tension],
    round_number: int,
    already_asked: set[str],
) -> list[SelectedSlot]:
    """§4.2: top <=4 in round 1, <=3 in round 2; round 2 is skipped entirely
    if the remaining total information value is below threshold."""
    ranked = rank_candidates(profile, tensions, already_asked)
    max_q = ROUND1_MAX_QUESTIONS if round_number <= 1 else ROUND2_MAX_QUESTIONS

    if round_number >= 2:
        remaining_value = sum(c.info_value for c in ranked)
        if remaining_value < ROUND2_INFO_VALUE_THRESHOLD:
            return []

    return ranked[:max_q]


def selected_from_paths(
    profile: TravellerProfile, tensions: list[Tension], paths: list[str]
) -> list[SelectedSlot]:
    """Reconstructs minimal SelectedSlot entries for a set of slot_paths from
    a prior round -- used when processing that round's answer (e.g. "you
    decide"), after `bb.pending_questions` has already been cleared by the
    engine on resume (see app/orchestrator/engine.py::submit_message)."""
    tension_by_id = {t.id: t for t in tensions}
    out: list[SelectedSlot] = []
    for path in paths:
        if path.startswith("tension:"):
            tension = tension_by_id.get(path.split(":", 1)[1])
            if tension is not None:
                out.append(SelectedSlot(slot_path=path, info_value=10.0, weight=10, impacts=[], reason="tension", tension=tension))
            continue
        sensitivity = get_by_path(path)
        if sensitivity is None:
            continue
        out.append(SelectedSlot(slot_path=path, info_value=0.0, weight=sensitivity.weight, impacts=list(sensitivity.impacts), reason="unknown"))
    return out


# --- Seasonal hard warnings (problem statement §13) -------------------------

_HEAT_MONTHS = {4, 5, 6}
_DESERT_KEYWORDS = ("jaisalmer", "desert", "sam dunes", "khuri", "thar", "bikaner")


def _extract_month(raw: str | None) -> int | None:
    if not raw:
        return None
    parsed = dateparser.parse(raw, settings={"PREFER_DATES_FROM": "future"})
    if parsed is not None:
        return parsed.month
    try:
        from dateparser.search import search_dates

        found = search_dates(raw, settings={"PREFER_DATES_FROM": "future"}) or []
        if found:
            return found[0][1].month
    except ImportError:  # pragma: no cover
        pass
    return None


def seasonal_warnings(profile: TravellerProfile, raw_message: str = "") -> list[str]:
    """Deterministic, factual, never LLM-paraphrased (a season/heat claim is
    exactly the kind of fact that must not drift through a prose rewrite)."""
    warnings: list[str] = []
    month = _extract_month(profile.fundamentals.travel_dates.value)
    if month in _HEAT_MONTHS:
        interests = profile.taste.interest_weights.value or {}
        desert_weight = interests.get(Interest.desert_dunes, 0)
        mentions_desert = any(k in raw_message.lower() for k in _DESERT_KEYWORDS)
        if (desert_weight and desert_weight >= 5) or mentions_desert:
            warnings.append(
                "Your dates fall in peak heat season (Apr-Jun, often 45C+). Desert legs like "
                "Jaisalmer/Sam dunes are physically tough and can be risky at midday -- we'll cap "
                "outdoor time to early morning if you go ahead, but shifting dates would help a lot."
            )
    return warnings


# --- "You decide" -> persona defaults ---------------------------------------

_DEFAULT_REASON = "no answer given -- applied our default for this kind of trip"

# One safe, generic default per clarify-able slot (problem-statement §4's
# generic traveller) so "you decide" always reaches a plan, even for
# hard-required fields like dates/duration/mobility -- those are the fields
# where silently guessing wrong would be worst, so their generic defaults are
# deliberately conservative (widest season window, most common group shape,
# "no known constraint" rather than inventing a restriction).
GENERIC_DEFAULTS: dict[str, Any] = {
    "fundamentals.travel_dates": "flexible -- anytime in the Oct-Mar cool season",
    "fundamentals.trip_duration": 5,
    "fundamentals.date_flexibility": 5,
    "fundamentals.origin": "Delhi",
    "fundamentals.entry_exit_prefs": "round-trip, same city",
    "fundamentals.onward_travel": "no onward travel",
    "party.group_composition": "2 adults",
    "party.mobility": "no mobility constraints",
    "party.health": "no specific health considerations",
    "party.dietary": [],
    "party.street_food_adventurousness": 3,
    "party.languages": ["English"],
    "party.nationality": "Indian",
    "party.solo_female_mode": False,
    "party.special_occasion": "general leisure trip",
    "party.prior_experience": "first time in Rajasthan",
    "budget.total_budget": "mid-range, about Rs 8,000-12,000/day per person",
    "budget.budget_style": BudgetStyle.mid_range,
    "budget.splurge_priorities": ["stays"],
    "budget.comfort_bands": "moderate",
    "budget.payment_prefs": "cards plus some cash",
    "taste.interest_weights": {
        Interest.forts_palaces: 8, Interest.food: 6, Interest.crafts_textiles: 5, Interest.photography: 5,
    },
    "taste.iconic_offbeat_dial": 4,
    "taste.pace": PaceLevel.balanced,
    "taste.crowd_tolerance": 5,
    "taste.luxury_authenticity_dial": 5,
    "taste.guided_independent": 5,
    "taste.morning_night": "morning person",
    "taste.shopping_interests": "general souvenirs",
    "taste.photography_intent": "casual",
    "taste.ethical_prefs": ["no elephant rides"],
    "taste.nightlife_style": "quiet evenings",
    "taste.wellness": "not a priority",
    "accommodation.property_character": [StayCharacter.boutique],
    "accommodation.star_band": "3-4 star equivalent",
    "accommodation.must_have_amenities": ["AC"],
    "accommodation.location_pref": "central/old-city",
    "accommodation.one_splurge_night": True,
    "accommodation.desert_camp_pref": "mid-tier camp",
    "transport.intercity_mode": [IntercityMode.private_car],
    "transport.max_drive_hours_per_day": 5,
    "transport.road_trip_appetite": "enjoys a scenic stop or two",
    "transport.intracity_pref": "cabs/autos",
    "transport.arrival_departure_buffers": "standard buffers",
}

PERSONA_OVERRIDES: dict[str, dict[str, Any]] = {
    "honeymoon_couple": {
        "taste.pace": PaceLevel.relaxed,
        "taste.crowd_tolerance": 3,
        "taste.luxury_authenticity_dial": 4,
        "accommodation.property_character": [StayCharacter.haveli, StayCharacter.palace],
        "accommodation.one_splurge_night": True,
        "budget.budget_style": BudgetStyle.premium,
        "transport.intercity_mode": [IntercityMode.private_car],
        "transport.max_drive_hours_per_day": 5,
    },
    "backpacker_solo": {
        "taste.pace": PaceLevel.balanced,
        "taste.crowd_tolerance": 7,
        "taste.iconic_offbeat_dial": 6,
        "accommodation.property_character": [StayCharacter.hostel, StayCharacter.homestay],
        "budget.budget_style": BudgetStyle.backpacker,
        "transport.intercity_mode": [IntercityMode.train, IntercityMode.bus],
        "transport.max_drive_hours_per_day": 6,
    },
    "luxury_traveller": {
        "taste.pace": PaceLevel.relaxed,
        "taste.crowd_tolerance": 3,
        "taste.luxury_authenticity_dial": 2,
        "accommodation.property_character": [StayCharacter.palace],
        "budget.budget_style": BudgetStyle.luxury,
        "transport.intercity_mode": [IntercityMode.private_car],
        "transport.max_drive_hours_per_day": 4,
    },
    "multigen_family": {
        "taste.pace": PaceLevel.relaxed,
        "taste.crowd_tolerance": 4,
        "accommodation.property_character": [StayCharacter.boutique, StayCharacter.chain],
        "accommodation.must_have_amenities": ["lift", "pool"],
        "budget.budget_style": BudgetStyle.mid_range,
        "transport.intercity_mode": [IntercityMode.private_car],
        "transport.max_drive_hours_per_day": 3,
    },
    "domestic_weekender": {
        "taste.pace": PaceLevel.packed,
        "taste.crowd_tolerance": 5,
        "accommodation.property_character": [StayCharacter.boutique],
        "budget.budget_style": BudgetStyle.mid_range,
        "transport.intercity_mode": [IntercityMode.train, IntercityMode.private_car],
        "transport.max_drive_hours_per_day": 6,
    },
    "photography_culture": {
        "taste.pace": PaceLevel.balanced,
        "taste.crowd_tolerance": 4,
        "taste.photography_intent": "enthusiast",
        "accommodation.property_character": [StayCharacter.boutique, StayCharacter.haveli],
        "budget.budget_style": BudgetStyle.mid_range,
        "transport.max_drive_hours_per_day": 5,
    },
    "international_first_timer": {
        "taste.pace": PaceLevel.balanced,
        "taste.crowd_tolerance": 5,
        "taste.iconic_offbeat_dial": 3,
        "accommodation.property_character": [StayCharacter.boutique, StayCharacter.haveli],
        "budget.budget_style": BudgetStyle.mid_range,
        "transport.intercity_mode": [IntercityMode.private_car],
        "transport.max_drive_hours_per_day": 5,
    },
    # "default" persona intentionally has no overrides -- GENERIC_DEFAULTS
    # alone already covers every slot sensibly for a generic traveller.
    "default": {},
}


def classify_persona(profile: TravellerProfile) -> str:
    """Best-effort persona classification from problem-statement §4, used
    only to pick a defaults bundle for "you decide" -- never to override an
    explicit answer."""
    occasion = (profile.party.special_occasion.value or "").lower()
    if any(k in occasion for k in ("honeymoon", "anniversary", "babymoon", "proposal")):
        return "honeymoon_couple"

    budget_style = profile.budget.budget_style.value
    if budget_style == BudgetStyle.backpacker:
        return "backpacker_solo"
    if budget_style == BudgetStyle.luxury:
        return "luxury_traveller"

    group = (profile.party.group_composition.value or "").lower()
    if any(k in group for k in ("senior", "grandma", "grandpa", "elderly", "kids", "child")):
        return "multigen_family"

    duration = profile.fundamentals.trip_duration.value
    origin = (profile.fundamentals.origin.value or "").lower()
    domestic_origins = ("delhi", "mumbai", "bangalore", "bengaluru", "pune", "gurgaon", "gurugram", "hyderabad")
    if duration is not None and duration <= 4 and any(o in origin for o in domestic_origins):
        return "domestic_weekender"

    interests = profile.taste.interest_weights.value or {}
    if interests.get(Interest.photography, 0) >= 7:
        return "photography_culture"

    nationality = (profile.party.nationality.value or "").lower()
    prior = (profile.party.prior_experience.value or "").lower()
    if "first" in prior or (nationality and nationality not in ("india", "indian")):
        return "international_first_timer"

    return "default"


def apply_you_decide(
    profile: TravellerProfile,
    selected: list[SelectedSlot],
) -> tuple[TravellerProfile, list[DefaultApplied], list[Tension]]:
    """Applies persona defaults for exactly the slots that were selected for
    this round's questions (never all unknown slots globally -- only what
    was actually asked and left unanswered). Returns the mutated profile,
    the disclosure notes, and any tensions that were among the selection
    (caller marks them resolved)."""
    persona = classify_persona(profile)
    overrides = PERSONA_OVERRIDES.get(persona, {})
    applied: list[DefaultApplied] = []
    resolved_tensions: list[Tension] = []

    for candidate in selected:
        if candidate.reason == "tension" and candidate.tension is not None:
            resolved_tensions.append(candidate.tension)
            applied.append(
                DefaultApplied(
                    slot_path=candidate.slot_path,
                    value=None,
                    reason=f"tension left to our judgment: {candidate.tension.description}",
                )
            )
            continue

        value = overrides.get(candidate.slot_path, GENERIC_DEFAULTS.get(candidate.slot_path))
        if value is None:
            continue
        _set_slot(profile, candidate.slot_path, value, Provenance.inferred, 0.4)
        applied.append(
            DefaultApplied(
                slot_path=candidate.slot_path,
                value=value.value if hasattr(value, "value") else value,
                reason=f"{_DEFAULT_REASON} ({persona.replace('_', ' ')})",
            )
        )

    return profile, applied, resolved_tensions


# --- LLM step: phrase the selected slots as questions -----------------------

async def phrase_questions(
    gateway: LLMGateway,
    *,
    trip_id: str,
    round_number: int,
    selected: list[SelectedSlot],
    profile: TravellerProfile,
) -> tuple[list[Question], int]:
    if not selected:
        return [], 0

    payload = {
        "round": round_number,
        "known_profile_summary": _summarize_known(profile),
        "slots": [
            {
                "slot_path": c.slot_path,
                "reason": c.reason,
                "impacts": c.impacts,
                "suggested_quick_options": c.quick_options,
                "tension_description": c.tension.description if c.tension else None,
            }
            for c in selected
        ],
    }
    result = await gateway.call(
        agent="clarify",
        prompt_id="phrase",
        payload=payload,
        output_schema=ClarifyPhraseResult,
        tier=ModelTier.GROQ_70B,
        max_output_tokens=800,
        trip_id=trip_id,
    )

    by_path = {c.slot_path: c for c in selected}
    questions: list[Question] = []
    for i, pq in enumerate(result.data.questions):
        candidate = by_path.get(pq.slot_path)
        quick_options = list(pq.quick_options) or (list(candidate.quick_options) if candidate else [])
        if "You decide" not in quick_options:
            quick_options.append("You decide")
        questions.append(
            Question(
                id=f"clarify-r{round_number}-{i}",
                text=pq.text,
                quick_options=quick_options,
                slot_path=pq.slot_path,
                impacts=list(candidate.impacts) if candidate else [],
            )
        )
    return questions, result.prompt_tokens + result.completion_tokens


def _summarize_known(profile: TravellerProfile) -> dict[str, Any]:
    """A compact explicit/inferred-only view -- keeps the phrasing prompt's
    payload small (token budget) instead of dumping the full profile JSON."""
    summary: dict[str, Any] = {}
    for group_name in TravellerProfile.model_fields:
        if group_name == "schema_version":
            continue
        group = getattr(profile, group_name)
        for field_name in type(group).model_fields:
            slot = getattr(group, field_name)
            if slot.status != Provenance.unknown:
                summary[f"{group_name}.{field_name}"] = {"value": _jsonable(slot.value), "status": slot.status.value}
    return summary


def _jsonable(value: Any) -> Any:
    if isinstance(value, list):
        return [_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {str(k.value if hasattr(k, "value") else k): _jsonable(v) for k, v in value.items()}
    return value.value if hasattr(value, "value") else value

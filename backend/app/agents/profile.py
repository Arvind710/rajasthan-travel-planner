"""Traveller Profile Agent (Phase 4 §4.3, architecture.md §4.3). Pure code,
no LLM step: merge precedence, taste-vector computation, hard-constraint
extraction, and freezing the profile so later mutation is caught rather than
silently corrupting an in-flight plan.
"""

from typing import Any

from app.dal.scoring import Dials
from app.models.traveller import Interest, Provenance, Slot, TravellerProfile
from app.orchestrator.blackboard import Blackboard

_RANK = {Provenance.unknown: 0, Provenance.inferred: 1, Provenance.explicit: 2}


class ProfileAlreadyFrozenError(RuntimeError):
    """Raised when something tries to mutate a trip's profile after
    PROFILE_FREEZE already ran for it -- the frozen profile is the contract
    every downstream agent (routing, itinerary, composer) scores against;
    silently changing it mid-plan would make results non-reproducible."""


def merge_slot(existing: Slot[Any], incoming: Slot[Any]) -> Slot[Any]:
    """Precedence: explicit > inferred > unknown (§4.3's "explicit answer >
    panel edit > inferred > default" -- panel edits and chat answers both
    land as `explicit`, and "you decide" defaults land as `inferred` with a
    deliberately low confidence, see app/agents/clarify.py -- so this
    3-level status ranking already encodes the full precedence chain).
    A newer explicit statement always overrides an older one (EC-B-02); an
    `unknown` incoming slot never regresses an already-known value."""
    if incoming.status == Provenance.unknown:
        return existing
    if existing.status == Provenance.unknown:
        return incoming
    if incoming.status == Provenance.explicit:
        return incoming  # explicit always wins, and newer explicit beats older explicit
    if existing.status == Provenance.explicit:
        return existing  # existing explicit beats an incoming (re-)inference
    # both inferred: prefer higher confidence; ties go to the newer (incoming) read
    existing_confidence = existing.confidence or 0.0
    incoming_confidence = incoming.confidence or 0.0
    return incoming if incoming_confidence >= existing_confidence else existing


def merge_profiles(base: TravellerProfile, incoming: TravellerProfile) -> TravellerProfile:
    """Field-by-field merge of `incoming` on top of `base` using
    `merge_slot`'s precedence. Returns a new profile; never mutates `base`."""
    merged = base.model_copy(deep=True)
    for group_name in TravellerProfile.model_fields:
        if group_name == "schema_version":
            continue
        base_group = getattr(merged, group_name)
        incoming_group = getattr(incoming, group_name)
        for field_name in type(base_group).model_fields:
            existing_slot = getattr(base_group, field_name)
            incoming_slot = getattr(incoming_group, field_name)
            setattr(base_group, field_name, merge_slot(existing_slot, incoming_slot))
    return merged


def compute_taste_vector(profile: TravellerProfile) -> dict[str, float]:
    """Interest weights normalized to Σ=1 (§4.3). An entity/city with no
    taste_tags overlap at all still gets a nonzero base via app/dal/scoring's
    own baseline; a degenerate all-zero request here would make every
    downstream taste_score() term vanish, so an unset/all-zero interest
    vector defaults to an even split across all eleven interests rather than
    an empty dict."""
    weights = profile.taste.interest_weights.value or {}
    total = sum(max(w, 0) for w in weights.values())
    if total <= 0:
        interests = list(Interest)
        return {i.value: 1.0 / len(interests) for i in interests}
    return {
        (k.value if hasattr(k, "value") else str(k)): max(w, 0) / total
        for k, w in weights.items()
    }


def _dial(value: int | None) -> float:
    """0-10 scale, default 5.0 (neutral -- matches the unknown-slot default,
    so an unanswered dial doesn't skew scoring). Clamped: the LLM extraction
    step fills these slots and nothing else bounds them, so an out-of-range
    value (999, -5) would otherwise multiply straight into taste scoring."""
    if value is None:
        return 5.0
    return min(max(float(value), 0.0), 10.0)


def compute_dials(profile: TravellerProfile) -> Dials:
    taste = profile.taste
    return Dials(
        iconic_offbeat=_dial(taste.iconic_offbeat_dial.value),
        luxury_authenticity=_dial(taste.luxury_authenticity_dial.value),
        crowd_tolerance=_dial(taste.crowd_tolerance.value),
    )


def compute_hard_constraints(profile: TravellerProfile) -> dict[str, Any]:
    """Problem statement §9.1: dates, budget cap, mobility, dietary, drive-time
    caps, park booking windows -- pruning inputs for Routing/Itinerary. A
    missing max_drive_hours_per_day defaults to 6h/day (a commonly-cited
    Rajasthan road-trip comfort ceiling), never "no cap" (INV-2: a hard
    constraint that's silently absent is worse than a conservative default)."""
    party = profile.party
    mobility_text = (party.mobility.value or "").lower()
    accessibility_required = any(
        k in mobility_text
        for k in (
            "wheelchair", "stairs", "limited mobility", "limited stamina", "cannot climb", "no stairs",
            "can't climb", "cant climb", "walker", "walking frame", "mobility scooter", "crutch",
            "can't walk", "cant walk", "cannot walk", "bad knee", "knee trouble", "knee problem",
            "hip replacement", "post-surgery", "post surgery",
        )
    )
    return {
        "travel_dates": profile.fundamentals.travel_dates.value,
        "trip_duration": profile.fundamentals.trip_duration.value,
        "budget_total": profile.budget.total_budget.value,
        "budget_style": profile.budget.budget_style.value.value if profile.budget.budget_style.value else None,
        "mobility": party.mobility.value,
        "accessibility_required": accessibility_required,
        "dietary": [d.value for d in (party.dietary.value or [])],
        # `is not None`, not `or`: an explicit 0 ("no driving at all") is a
        # legitimate, *stricter* cap and must never be silently relaxed to 6.
        "max_drive_hours_per_day": (
            profile.transport.max_drive_hours_per_day.value
            if profile.transport.max_drive_hours_per_day.value is not None
            else 6
        ),
        "solo_female_mode": bool(party.solo_female_mode.value),
    }


def freeze(bb: Blackboard) -> None:
    """Freezes `bb.profile` into `bb.profile_frozen` + derived taste vector /
    hard constraints. Raises `ProfileAlreadyFrozenError` on a second call for
    the same trip -- callers (ProfileFreezeHandler) must not call this twice."""
    if bb.profile_frozen is not None:
        raise ProfileAlreadyFrozenError(f"profile already frozen for trip {bb.trip_id}")
    frozen = bb.profile.model_copy(deep=True)
    bb.profile_frozen = frozen
    bb.taste_vector = compute_taste_vector(frozen)
    bb.hard_constraints = compute_hard_constraints(frozen)

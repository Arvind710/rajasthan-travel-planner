"""Revision loop (Phase 5 §4.9, problem-statement §6.4). A user message
arriving after a plan is DONE is classified into a fixed edit-intent
vocabulary (cheap Groq 8B tier, ~400 tokens), then either:

- a NARROW intent (`swap_activity`/`change_hotel`/`adjust_pace`/
  `change_budget`): handled entirely here -- a small, bounded,
  deterministic-core mutation of the ALREADY-COMPOSED `PlanDocument` (never
  a full replan), `plan_version` bumped, and an exact JSON-diff published as
  `plan_delta` so the UI shows only what changed. The state machine is never
  re-entered for these -- `bb.state` stays `DONE`.
- a WIDE intent (`add_city`/`remove_city`/`date_shift`, or anything the
  classifier can't confidently place): re-enters the state machine at the
  documented upstream state below. These genuinely change routing/dates, so
  a broader recompute is correct here, not a shortcut around "narrowest
  section" -- nothing downstream of routing is safe to keep otherwise.
"""

from __future__ import annotations

import copy
from typing import Any

from app.agents import budget as budget_agent
from app.agents import experiences as experiences_agent
from app.agents import itinerary as itinerary_agent
from app.agents import profile as profile_agent
from app.agents.schemas import RevisionClassifyResult
from app.llm.client import LLMGateway
from app.llm.types import ModelTier
from app.models.plan import BudgetLedger, Day, StayRecommendation
from app.orchestrator.blackboard import Blackboard
from app.orchestrator.events import DoneEvent, PlanDeltaEvent
from app.orchestrator.states import EngineContext, _resolve_start_date

# Documented re-entry table (§4.9's own requirement). Narrow intents never
# touch the state machine -- they're a single bounded mutation. Wide intents
# re-enter at ROUTE_SEARCH because a city/date change invalidates everything
# downstream of it; SECTION_BUILD is the honest fallback for an
# unclassifiable edit (rebuild the sections, keep the frozen profile/route).
NARROW_INTENTS = {"swap_activity", "change_hotel", "adjust_pace", "change_budget"}
WIDE_REENTRY_STATE: dict[str, str] = {
    "add_city": "ROUTE_SEARCH",
    "remove_city": "ROUTE_SEARCH",
    "date_shift": "ROUTE_SEARCH",
    "unknown": "SECTION_BUILD",
}

_BUSIER_KEYWORDS = ("busier", "packed", "more to do", "fuller", "add more", "more activities")
_CHEAPER_KEYWORDS = ("cheaper", "budget", "less expensive", "downgrade")
_NICER_KEYWORDS = ("nicer", "upgrade", "splurge", "fancier", "better hotel", "more luxurious")


def compute_json_diff(old: Any, new: Any, path: str = "") -> list[dict[str, Any]]:
    """Small, dependency-free RFC-6902-flavoured diff. Recurses into dicts
    and equal-length lists (so, e.g., one changed day inside `days[]` yields
    a `/days/3/...` path, not a whole-array replace); a list length change
    falls back to replacing that whole list -- still correct, just coarser."""
    ops: list[dict[str, Any]] = []
    if isinstance(old, dict) and isinstance(new, dict):
        for key in old:
            if key not in new:
                ops.append({"op": "remove", "path": f"{path}/{key}"})
        for key, new_val in new.items():
            child_path = f"{path}/{key}"
            if key not in old:
                ops.append({"op": "add", "path": child_path, "value": new_val})
            else:
                ops.extend(compute_json_diff(old[key], new_val, child_path))
        return ops
    if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
        for i, (o, n) in enumerate(zip(old, new, strict=True)):
            ops.extend(compute_json_diff(o, n, f"{path}/{i}"))
        return ops
    if old != new:
        return [{"op": "replace", "path": path or "/", "value": new}]
    return ops


async def classify(
    gateway: LLMGateway, *, trip_id: str, message: str, day_count: int, city_sequence: list[str]
) -> tuple[RevisionClassifyResult, int]:
    payload = {"message": message, "day_count": day_count, "city_sequence": city_sequence}
    result = await gateway.call(
        agent="revise",
        prompt_id="classify",
        payload=payload,
        output_schema=RevisionClassifyResult,
        tier=ModelTier.GROQ_8B,
        max_output_tokens=400,
        trip_id=trip_id,
    )
    return result.data, result.prompt_tokens + result.completion_tokens


# --- narrow-intent mutations (all operate on bb.itinerary_working / bb.candidates dicts) ---


def _find_droppable_activity(day: dict[str, Any]) -> int | None:
    acts = day.get("activities", [])
    for i in range(len(acts) - 1, -1, -1):
        a = acts[i]
        if not a.get("is_free_block") and not a.get("protected"):
            return i
    return None


def _find_free_slot(day: dict[str, Any]) -> int | None:
    for i, a in enumerate(day.get("activities", [])):
        if a.get("is_free_block") and not a.get("protected"):
            return i
    return None


async def _apply_adjust_pace(
    session: Any, gateway: LLMGateway, *, trip_id: str, bb: Blackboard, target_day: int, lazier: bool
) -> tuple[Day, int] | None:
    assert bb.profile_frozen is not None
    working_day = next((d for d in bb.itinerary_working if d["day_number"] == target_day), None)
    if working_day is None:
        return None
    working_day = copy.deepcopy(working_day)

    if lazier:
        idx = _find_droppable_activity(working_day)
        if idx is not None:
            act = working_day["activities"][idx]
            dropped_name = act["name"]
            act.update({
                "name": "Free time", "entity_id": "", "is_free_block": True, "protected": True,
                "reasons": [f"pace revision: {dropped_name} freed up on request for a more relaxed day"],
            })
        else:
            # Nothing droppable -- the day is already free time. "Lazier"
            # is still honourable narrowly: protect an existing free block
            # (so nothing may fill it later) instead of falling back to a
            # full section rebuild over a day that's already maximally lazy.
            idx = _find_free_slot(working_day)
            if idx is None:
                return None  # every block already protected -- genuinely nothing to do
            working_day["activities"][idx].update({
                "protected": True,
                "reasons": ["pace revision: free time protected on request for a more relaxed day"],
            })
        feedback = "Make this day read noticeably more relaxed -- fewer activities, more unhurried free time, gentler pace."
    else:
        idx = _find_free_slot(working_day)
        if idx is None:
            return None
        city_id = working_day["city_id"]
        used_ids = {a.get("entity_id") for a in working_day["activities"] if a.get("entity_id")}
        dials = profile_agent.compute_dials(bb.profile_frozen)
        ranked, _notes, _jeep, _sig = await experiences_agent.ranked_candidates_for_city(
            session, city_id, taste_vector=bb.taste_vector, dials=dials, occasion_trigger=False
        )
        candidate = next((e for e in ranked if e.id not in used_ids), None)
        if candidate is None:
            return None
        act = working_day["activities"][idx]
        act.update({
            "name": candidate.name, "entity_id": candidate.id, "is_free_block": False, "protected": False,
            "reasons": ["pace revision: added on request for a fuller day"],
        })
        feedback = "Make this day read noticeably fuller/busier -- there's one more activity than before; reflect that."

    packed_day = itinerary_agent.packed_day_from_dict(working_day)
    day, tokens = await itinerary_agent.renarrate_day_with_feedback(
        session, gateway, trip_id=trip_id, packed_day=packed_day, feedback=feedback
    )
    bb.itinerary_working = [working_day if d["day_number"] == target_day else d for d in bb.itinerary_working]
    return day, tokens


async def _apply_swap_activity(
    session: Any, gateway: LLMGateway, *, trip_id: str, bb: Blackboard, target_day: int
) -> tuple[Day, int] | None:
    assert bb.profile_frozen is not None
    working_day = next((d for d in bb.itinerary_working if d["day_number"] == target_day), None)
    if working_day is None:
        return None
    working_day = copy.deepcopy(working_day)
    idx = _find_droppable_activity(working_day)
    if idx is None:
        return None

    city_id = working_day["city_id"]
    used_ids = {a.get("entity_id") for a in working_day["activities"] if a.get("entity_id")}
    dials = profile_agent.compute_dials(bb.profile_frozen)
    ranked, _notes, _jeep, _sig = await experiences_agent.ranked_candidates_for_city(
        session, city_id, taste_vector=bb.taste_vector, dials=dials, occasion_trigger=False
    )
    candidate = next((e for e in ranked if e.id not in used_ids), None)
    if candidate is None:
        return None

    act = working_day["activities"][idx]
    old_name = act["name"]
    act.update({"name": candidate.name, "entity_id": candidate.id, "reasons": [f"swapped out {old_name!r} on request"]})

    packed_day = itinerary_agent.packed_day_from_dict(working_day)
    day, tokens = await itinerary_agent.renarrate_day_with_feedback(
        session, gateway, trip_id=trip_id, packed_day=packed_day,
        feedback=f"The traveller asked to swap out {old_name!r} for something else -- {candidate.name!r} has been "
        "substituted; write the day around that change.",
    )
    bb.itinerary_working = [working_day if d["day_number"] == target_day else d for d in bb.itinerary_working]
    return day, tokens


def _apply_change_hotel(bb: Blackboard, target_city: str | None, message: str) -> StayRecommendation | None:
    """A deterministic swap among the SAME candidate set the Accommodation
    Agent already ranked (top/runner-up/cheaper/splurge) -- no new LLM call,
    never an invented property (INV-1)."""
    stays = bb.candidates.get("stays", [])
    idx = next((i for i, s in enumerate(stays) if target_city and s.get("city", "").lower() == (target_city or "").lower()), None)
    if idx is None and len(stays) == 1:
        idx = 0
    if idx is None:
        return None

    current = stays[idx]
    lowered = message.lower()
    if any(k in lowered for k in _CHEAPER_KEYWORDS) and current.get("cheaper_alternative"):
        new_primary, note = current["cheaper_alternative"], "Switched to the cheaper alternative on request."
    elif any(k in lowered for k in _NICER_KEYWORDS) and current.get("splurge_alternative"):
        new_primary, note = current["splurge_alternative"], "Switched to the splurge alternative on request."
    elif current.get("runner_up"):
        new_primary, note = current["runner_up"], "Switched to the runner-up pick on request."
    else:
        return None

    updated = dict(current)
    updated["primary_stay"], updated["runner_up"] = new_primary, current["primary_stay"]
    updated["rationale"] = note
    bb.candidates["stays"][idx] = updated
    return StayRecommendation.model_validate(updated)


async def _apply_change_budget(
    session: Any, gateway: LLMGateway, *, trip_id: str, bb: Blackboard, message: str
) -> tuple[BudgetLedger, int] | None:
    route = bb.route or {}
    city_sequence = route.get("city_sequence", [])
    if not city_sequence or bb.profile_frozen is None:
        return None
    hard_constraints = dict(bb.hard_constraints)
    hard_constraints["budget_total"] = message  # the revision message itself states the new budget
    dials = profile_agent.compute_dials(bb.profile_frozen)
    start_date = _resolve_start_date(hard_constraints)
    result = await budget_agent.build_budget_section(
        session, gateway, trip_id=trip_id,
        stays=bb.candidates.get("stays", []), transport_legs=bb.candidates.get("transport", []),
        meals=bb.candidates.get("food", []), itinerary_days=bb.candidates.get("itinerary", []),
        city_sequence=city_sequence, nights_per_city=route.get("nights_per_city", {}),
        city_id_by_name=route.get("city_id_by_name", {}), profile_frozen=bb.profile_frozen,
        taste_vector=bb.taste_vector, dials=dials, hard_constraints=hard_constraints,
        month=start_date.month, local_context=bb.local_context,
    )
    bb.candidates["stays"] = result.stays_after_arbitration
    bb.hard_constraints["budget_total"] = message
    return result.ledger, result.tokens


async def _dispatch_adjust_pace(session: Any, ctx: EngineContext, bb: Blackboard, classification: RevisionClassifyResult, message: str, new_plan: Any) -> bool:
    if not classification.target_day:
        return False
    lazier = not any(k in message.lower() for k in _BUSIER_KEYWORDS)
    result = await _apply_adjust_pace(session, ctx.gateway, trip_id=bb.trip_id, bb=bb, target_day=classification.target_day, lazier=lazier)
    if result is None:
        return False
    day, day_tokens = result
    bb.spend(ModelTier.GROQ_70B.value, day_tokens)
    new_plan.days = [day if d.day_number == day.day_number else d for d in new_plan.days]
    return True


async def _dispatch_swap_activity(session: Any, ctx: EngineContext, bb: Blackboard, classification: RevisionClassifyResult, message: str, new_plan: Any) -> bool:
    if not classification.target_day:
        return False
    result = await _apply_swap_activity(session, ctx.gateway, trip_id=bb.trip_id, bb=bb, target_day=classification.target_day)
    if result is None:
        return False
    day, day_tokens = result
    bb.spend(ModelTier.GROQ_70B.value, day_tokens)
    new_plan.days = [day if d.day_number == day.day_number else d for d in new_plan.days]
    return True


async def _dispatch_change_hotel(session: Any, ctx: EngineContext, bb: Blackboard, classification: RevisionClassifyResult, message: str, new_plan: Any) -> bool:
    updated_stay = _apply_change_hotel(bb, classification.target_city, message)
    if updated_stay is None:
        return False
    new_plan.stays = [updated_stay if s.city == updated_stay.city else s for s in new_plan.stays]
    return True


async def _dispatch_change_budget(session: Any, ctx: EngineContext, bb: Blackboard, classification: RevisionClassifyResult, message: str, new_plan: Any) -> bool:
    result = await _apply_change_budget(session, ctx.gateway, trip_id=bb.trip_id, bb=bb, message=message)
    if result is None:
        return False
    ledger, ledger_tokens = result
    bb.spend(ModelTier.GROQ_70B.value, ledger_tokens)
    new_plan.ledger = ledger
    bb.ledger = ledger.model_dump(mode="json")
    return True


_NARROW_DISPATCH = {
    "adjust_pace": _dispatch_adjust_pace,
    "swap_activity": _dispatch_swap_activity,
    "change_hotel": _dispatch_change_hotel,
    "change_budget": _dispatch_change_budget,
}


async def handle_revision(bb: Blackboard, ctx: EngineContext, message: str) -> None:
    """Entry point from `engine.py::submit_message` when a message arrives
    for a trip already at DONE. Mutates `bb` in place: narrow intents are
    fully resolved here (a `plan_delta` is published, `bb.state` stays
    DONE); wide intents just get `bb.record_transition`'d to the correct
    upstream state, and the caller's normal `run_until_wait` continues from
    there exactly like a fresh run would."""
    assert bb.draft_plan is not None
    assert ctx.session_factory is not None
    route = bb.route or {}

    classification, tokens = await classify(
        ctx.gateway, trip_id=bb.trip_id, message=message,
        day_count=len(bb.draft_plan.days), city_sequence=route.get("city_sequence", []),
    )
    bb.spend(ModelTier.GROQ_8B.value, tokens)

    if classification.intent not in NARROW_INTENTS:
        if classification.intent == "date_shift":
            # The re-entered pipeline reads dates from hard_constraints --
            # without this, a date-shift revision re-runs ROUTE_SEARCH with
            # the OLD dates and changes nothing.
            from app.agents.intent import extract_date_phrases

            phrases = extract_date_phrases(message)
            if phrases:
                bb.hard_constraints["travel_dates"] = phrases[0]
        bb.reset_for_reentry()
        bb.record_transition(WIDE_REENTRY_STATE.get(classification.intent, "SECTION_BUILD"))
        return

    old_dump = bb.draft_plan.model_dump(mode="json")
    new_plan = bb.draft_plan.model_copy(deep=True)

    async with ctx.session_factory() as session:
        handled = await _NARROW_DISPATCH[classification.intent](session, ctx, bb, classification, message, new_plan)

    if not handled:
        # Honest fallback: the classifier named a day/city that doesn't
        # exist, or nothing narrow was applicable -- rebuild the sections
        # rather than silently doing nothing.
        bb.reset_for_reentry()
        bb.record_transition("SECTION_BUILD")
        return

    new_plan.plan_version = bb.draft_plan.plan_version + 1
    diff = compute_json_diff(old_dump, new_plan.model_dump(mode="json"))
    bb.draft_plan = new_plan
    # The narrow path never re-enters run_until_wait's loop (bb.state stays
    # DONE, a terminal state), so nothing downstream will checkpoint for us --
    # without this save the revised plan exists only in memory and in the
    # published delta's trace row: GET /plan, PDF/ics/share exports and any
    # later revision would all silently serve the PRE-revision plan, and the
    # idempotency key recorded by submit_message would never persist either.
    await ctx.checkpoint(bb)
    await ctx.bus.publish(bb.trip_id, PlanDeltaEvent(json_patch=diff))
    # A terminal DoneEvent with the bumped version, matching what a wide
    # revision (or the initial run) publishes via run_until_wait -- the
    # frontend keys "revision finished" (clearing its 'applying your
    # change...' state) and the share-view "an update exists" hint off the
    # plan_version carried by `done` events, never off the delta alone.
    await ctx.bus.publish(bb.trip_id, DoneEvent(plan_version=new_plan.plan_version))

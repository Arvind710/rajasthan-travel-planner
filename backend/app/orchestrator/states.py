from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from typing import Any, Protocol

import dateparser
from pydantic import BaseModel

from app.agents import clarify, composer, intent, itinerary, routing
from app.agents import profile as profile_agent
from app.dal.routing import road_matrix_for
from app.llm import LLMResult, ModelTier
from app.llm.client import LLMGateway
from app.llm.stub_schemas import StubEchoResult
from app.orchestrator.blackboard import (
    CLARIFY_MAX_ROUNDS,
    SECTION_BUILD_DOMAINS,
    Blackboard,
)
from app.orchestrator.bus import EventBus
from app.orchestrator.events import (
    AgentStatusEvent,
    NoticeEvent,
    PlanDeltaEvent,
    QuestionEvent,
    QuestionItem,
    SectionReadyEvent,
)
from app.orchestrator.gates import run_hallucination_gate


class StateResult(BaseModel):
    next_state: str | None = None
    wait: bool = False


class EngineContext:
    """Threaded through every state handler: event bus, LLM gateway, a
    checkpoint callback so long-running states (SECTION_BUILD) can persist
    partial progress instead of losing it on crash, and a DB session factory
    so real agents (Phase 4+) can query the KB through the DAL."""

    def __init__(
        self,
        bus: EventBus,
        gateway: LLMGateway,
        checkpoint: Callable[[Blackboard], Awaitable[None]],
        session_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.bus = bus
        self.gateway = gateway
        self.checkpoint = checkpoint
        self.session_factory = session_factory


class StateHandler(Protocol):
    name: str

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult: ...


async def _stub_call(
    ctx: EngineContext, bb: Blackboard, agent: str, extra_payload: dict | None = None
) -> LLMResult[StubEchoResult]:
    # NOTE: trip_id is deliberately excluded from the payload -- it's passed to
    # gateway.call() separately for llm_calls logging only. Including it here
    # would make the fixture key (hashed over the payload) different for every
    # trip, breaking replay across runs.
    payload = {"state": bb.state, **(extra_payload or {})}
    result = await ctx.gateway.call(
        agent=agent,
        prompt_id="stub",
        payload=payload,
        output_schema=StubEchoResult,
        tier=ModelTier.GROQ_70B,
        max_output_tokens=150,
        trip_id=bb.trip_id,
    )
    bb.spend(result.tier.value, result.prompt_tokens + result.completion_tokens)
    return result


class IntakeHandler:
    """Phase 4 §4.1: deterministic pre-pass + one LLM call into a full
    TravellerProfile, merged onto whatever's already known, plus
    deterministic contradiction (`tensions[]`) detection."""

    name = "INTAKE"

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="intake", message="Reading your request..."))
        last_user_msg = next((t.content for t in reversed(bb.conversation) if t.role == "user"), "")

        extracted, tokens = await intent.extract_profile(
            ctx.gateway, trip_id=bb.trip_id, message=last_user_msg, known_profile=bb.profile
        )
        bb.spend(ModelTier.GROQ_70B.value, tokens)
        bb.profile = profile_agent.merge_profiles(bb.profile, extracted)

        existing_ids = {t.id for t in bb.tensions}
        for tension in intent.detect_tensions(bb.profile):
            if tension.id not in existing_ids:
                bb.tensions.append(tension)
                existing_ids.add(tension.id)

        await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="intake", message="Got it -- let's fill in the gaps."))
        return StateResult(next_state="CLARIFY")


class ClarifyHandler:
    """Phase 4 §4.2. Deterministic slot ranking picks what to ask; the LLM
    only phrases it. Structural round cap is enforced independently by
    app/orchestrator/engine.py::_apply_structural_bounds."""

    name = "CLARIFY"

    async def _process_answer(self, bb: Blackboard, ctx: EngineContext, message: str) -> None:
        last_round_paths = bb.clarify_last_round_slots
        if clarify.is_you_decide(message):
            selected = clarify.selected_from_paths(bb.profile, bb.tensions, last_round_paths)
            bb.profile, applied, resolved_tensions = clarify.apply_you_decide(bb.profile, selected)
            bb.defaults_applied.extend(applied)
            resolved_ids = {t.id for t in resolved_tensions}
            for tension in bb.tensions:
                if tension.id in resolved_ids:
                    tension.resolved = True
        else:
            extracted, tokens = await intent.extract_profile(
                ctx.gateway, trip_id=bb.trip_id, message=message, known_profile=bb.profile
            )
            bb.spend(ModelTier.GROQ_70B.value, tokens)
            bb.profile = profile_agent.merge_profiles(bb.profile, extracted)
            # Best-effort: a free-text answer covering a tension's slots
            # resolves it (full contradiction-specific re-check is Phase 4
            # evals-hardening scope, not core).
            for tension in bb.tensions:
                if f"tension:{tension.id}" in last_round_paths:
                    tension.resolved = True

        for path in last_round_paths:
            if path not in bb.clarify_asked_paths:
                bb.clarify_asked_paths.append(path)

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        if bb.clarify_round > 0:
            last_user_msg = next((t.content for t in reversed(bb.conversation) if t.role == "user"), "")
            await self._process_answer(bb, ctx, last_user_msg)

        next_round = bb.clarify_round + 1
        already_asked = set(bb.clarify_asked_paths)
        # Never phrase (and spend an LLM call on) a round the engine's own
        # structural cap would discard anyway (app/orchestrator/engine.py's
        # _apply_structural_bounds enforces CLARIFY_MAX_ROUNDS regardless).
        selected = (
            clarify.select_for_round(bb.profile, bb.tensions, next_round, already_asked)
            if next_round <= CLARIFY_MAX_ROUNDS
            else []
        )

        if not selected:
            bb.pending_questions = None
            await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="clarify", message="That's everything we need -- locking in your profile."))
            return StateResult(next_state="PROFILE_FREEZE")

        if next_round == 1:
            last_user_msg = next((t.content for t in reversed(bb.conversation) if t.role == "user"), "")
            for warning in clarify.seasonal_warnings(bb.profile, last_user_msg):
                if warning not in bb.contextual_warnings:
                    bb.contextual_warnings.append(warning)
                    await ctx.bus.publish(bb.trip_id, NoticeEvent(code="SEASONAL_WARNING", message=warning))

        questions, tokens = await clarify.phrase_questions(
            ctx.gateway, trip_id=bb.trip_id, round_number=next_round, selected=selected, profile=bb.profile
        )
        bb.spend(ModelTier.GROQ_70B.value, tokens)

        bb.clarify_round = next_round
        bb.clarify_last_round_slots = [s.slot_path for s in selected]
        bb.pending_questions = questions
        await ctx.bus.publish(
            bb.trip_id,
            QuestionEvent(
                round=next_round,
                questions=[
                    QuestionItem(id=q.id, text=q.text, quick_options=q.quick_options) for q in questions
                ],
            ),
        )
        return StateResult(wait=True)


class ProfileFreezeHandler:
    """Phase 4 §4.3: pure code, no LLM."""

    name = "PROFILE_FREEZE"

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        if bb.profile_frozen is None:
            profile_agent.freeze(bb)
        await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="profile_freeze", message="Profile locked in."))
        return StateResult(next_state="ROUTE_SEARCH")


def _resolve_start_date(hard_constraints: dict[str, Any]) -> date:
    raw = hard_constraints.get("travel_dates")
    if raw:
        parsed = dateparser.parse(str(raw), settings={"PREFER_DATES_FROM": "future"})
        if parsed is not None:
            return parsed.date()
    return date.today() + timedelta(days=60)


def _entry_exit_allows_open_jaw(profile_frozen: Any) -> bool:
    raw = (profile_frozen.fundamentals.entry_exit_prefs.value or "").lower()
    if "same" in raw or "round trip" in raw or "return to" in raw:
        return False
    return True  # default: open-jaw allowed unless the user said otherwise


class RouteSearchHandler:
    """Phase 4 §4.4: deterministic circuit enumeration + scoring, one LLM
    call to pick among the top 3 and write the why/rejected prose."""

    name = "ROUTE_SEARCH"

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="route_search", message="Scouting the circuit..."))
        assert ctx.session_factory is not None
        assert bb.profile_frozen is not None

        async with ctx.session_factory() as session:
            dials = profile_agent.compute_dials(bb.profile_frozen)
            candidates = await routing.score_cities(session, bb.taste_vector, dials)
            await routing.annotate_schedulable_units(session, candidates)

            if not candidates:
                bb.route = {"city_sequence": [], "nights_per_city": {}, "why": "No destinations available in the knowledge base.", "rejected": [], "city_id_by_name": {}}
                await ctx.bus.publish(bb.trip_id, NoticeEvent(code="ROUTE_EMPTY", message="We couldn't find any destinations to route -- this is a KB gap, not your input."))
                return StateResult(next_state="SECTION_BUILD")

            hc = bb.hard_constraints
            total_nights = hc.get("trip_duration") or 5
            max_drive = hc.get("max_drive_hours_per_day") or 6
            pace = bb.profile_frozen.taste.pace.value
            open_jaw = _entry_exit_allows_open_jaw(bb.profile_frozen)

            crowd_tolerance = bb.profile_frozen.taste.crowd_tolerance.value
            crowd_tolerance = crowd_tolerance if crowd_tolerance is not None else 5
            trip_start = _resolve_start_date(hc)
            trip_end = trip_start + timedelta(days=total_nights)
            candidates, festival_dropped = await routing.drop_festival_conflicted_cities(
                session, candidates, start_date=trip_start, end_date=trip_end, crowd_tolerance=crowd_tolerance,
            )

            road_hours = await road_matrix_for(session, [c.id for c in candidates])
            audits = routing.enumerate_circuits(
                candidates, road_hours,
                total_nights=total_nights, max_drive_hours_per_day=max_drive,
                pace=pace, open_jaw_allowed=open_jaw,
            )
            top3 = audits[: routing.TOP_N_CANDIDATES]
            bb.route_candidates = top3

            rejected = festival_dropped + (routing.annotate_rejected_cities(top3[0], candidates, max_drive) if top3 else [])
            chosen_id, why, rejected_lines, tokens = await routing.justify(
                ctx.gateway, trip_id=bb.trip_id, candidates=top3, rejected_cities=rejected
            )
            bb.spend(ModelTier.GROQ_70B.value, tokens)
            # EC-C-13: a festival-driven drop must survive to the final plan's
            # reasoning layer even if the LLM's own "rejected" prose happened
            # to omit it (INV-3 -- no silent degradation of a safety-relevant
            # crowd-avoidance decision).
            for dropped in festival_dropped:
                line = f"{dropped.city}: {dropped.reason}"
                if line not in rejected_lines:
                    rejected_lines.append(line)

            chosen = next((c for c in top3 if c.candidate_id == chosen_id), top3[0] if top3 else None)
            bb.chosen_route_id = chosen.candidate_id if chosen else None
            bb.route = {
                "city_sequence": chosen.city_sequence if chosen else [],
                "nights_per_city": chosen.nights_per_city if chosen else {},
                "total_road_hours": chosen.total_road_hours if chosen else 0.0,
                "why": why,
                "rejected": rejected_lines,
                "city_id_by_name": {c.name: c.id for c in candidates},
            }

        await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="route_search", message=(why or "Route chosen.")[:280]))
        return StateResult(next_state="SECTION_BUILD")


class SectionBuildHandler:
    """KB-parallel in the real design, LLM-serial here. `itinerary` runs the
    real Phase 4 agent; stays/transport/food/experiences stay stubs (their
    real agents are Phase 5 scope -- Composer v1 marks those sections
    `pending`). Checkpoints after each domain so a crash mid-build resumes
    without redoing already-finished domains."""

    name = "SECTION_BUILD"

    async def _build_itinerary(self, bb: Blackboard, ctx: EngineContext) -> None:
        assert ctx.session_factory is not None
        assert bb.profile_frozen is not None
        route = bb.route or {}
        city_id_by_name: dict[str, str] = route.get("city_id_by_name", {})
        nights_map: dict[str, int] = route.get("nights_per_city", {})
        city_sequence = [
            (city_id_by_name[name], name, nights_map.get(name, 1))
            for name in route.get("city_sequence", [])
            if name in city_id_by_name
        ]
        if not city_sequence:
            bb.candidates["itinerary"] = []
            bb.itinerary_working = []
            return

        start_date = _resolve_start_date(bb.hard_constraints)
        async with ctx.session_factory() as session:
            dials = profile_agent.compute_dials(bb.profile_frozen)
            packed = await itinerary.pack_days(
                session,
                city_sequence=city_sequence,
                start_date=start_date,
                profile_frozen=bb.profile_frozen,
                taste_vector=bb.taste_vector,
                dials=dials,
                hard_constraints=bb.hard_constraints,
            )
            narrated, tokens = await itinerary.narrate_days(session, ctx.gateway, trip_id=bb.trip_id, packed_days=packed)
            bb.spend(ModelTier.GROQ_70B.value, tokens)
            bb.candidates["itinerary"] = [d.model_dump(mode="json") for d in narrated]
            bb.itinerary_working = [p.to_dict() for p in packed]

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        for domain in SECTION_BUILD_DOMAINS:
            if domain in bb.section_build_progress:
                continue
            await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent=domain, message=f"Building {domain}..."))

            if domain == "itinerary":
                await self._build_itinerary(bb, ctx)
                await ctx.bus.publish(
                    bb.trip_id,
                    SectionReadyEvent(path="itinerary", content=f"{len(bb.candidates.get('itinerary', []))} days planned"),
                )
            else:
                result = await _stub_call(ctx, bb, domain)
                bb.candidates[domain] = [result.data.note]
                await ctx.bus.publish(bb.trip_id, SectionReadyEvent(path=domain, content=result.data.note))

            bb.section_build_progress.append(domain)
            await ctx.checkpoint(bb)
        return StateResult(next_state="BUDGET_RECONCILE")


class BudgetReconcileHandler:
    name = "BUDGET_RECONCILE"

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        result = await _stub_call(ctx, bb, "budget_reconcile")
        bb.ledger = {"note": result.data.note, "total_estimated": 0.0}
        await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="budget_reconcile", message=result.data.note))
        return StateResult(next_state="CRITIC_LOOP")


class CriticLoopHandler:
    """Stub critic approves on the first pass. Uses the OpenAI tier, matching
    the real Taste Critic design (architecture.md §4.3)."""

    name = "CRITIC_LOOP"

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        bb.critic_round += 1
        result = await ctx.gateway.call(
            agent="critic",
            prompt_id="stub",
            payload={"state": bb.state, "round": bb.critic_round},
            output_schema=StubEchoResult,
            tier=ModelTier.OPENAI_MINI,
            max_output_tokens=150,
            trip_id=bb.trip_id,
        )
        bb.spend(result.tier.value, result.prompt_tokens + result.completion_tokens)
        bb.critic_findings.append({"round": bb.critic_round, "note": result.data.note, "approved": True})
        await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="critic", message=result.data.note))
        return StateResult(next_state="VERIFY")


class VerifyHandler:
    name = "VERIFY"

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        result = await _stub_call(ctx, bb, "verify")
        bb.verification = {"note": result.data.note, "checked_links": 0}
        await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="verify", message=result.data.note))
        return StateResult(next_state="COMPOSE")


class ComposeHandler:
    """Phase 4 §4.6/§4.7: assemble the PlanDocument, one LLM polish call,
    then the hallucination gate before the trip is allowed to reach DONE."""

    name = "COMPOSE"

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        plan = composer.assemble(bb)
        plan, tokens = await composer.polish(ctx.gateway, trip_id=bb.trip_id, plan=plan)
        bb.spend(ModelTier.GROQ_70B.value, tokens)

        assert ctx.session_factory is not None
        async with ctx.session_factory() as session:
            plan = await run_hallucination_gate(session, plan, bb)

        bb.draft_plan = plan
        await ctx.bus.publish(
            bb.trip_id,
            PlanDeltaEvent(json_patch=[{"op": "replace", "path": "/", "value": plan.model_dump(mode="json")}]),
        )
        if bb.gate_incidents:
            await ctx.bus.publish(
                bb.trip_id,
                NoticeEvent(
                    code="HALLUCINATION_GATE",
                    message=f"{len(bb.gate_incidents)} unverified item(s) were caught and removed from your plan.",
                ),
            )
        return StateResult(next_state="DONE")


STATE_TABLE: dict[str, StateHandler] = {
    "INTAKE": IntakeHandler(),
    "CLARIFY": ClarifyHandler(),
    "PROFILE_FREEZE": ProfileFreezeHandler(),
    "ROUTE_SEARCH": RouteSearchHandler(),
    "SECTION_BUILD": SectionBuildHandler(),
    "BUDGET_RECONCILE": BudgetReconcileHandler(),
    "CRITIC_LOOP": CriticLoopHandler(),
    "VERIFY": VerifyHandler(),
    "COMPOSE": ComposeHandler(),
}

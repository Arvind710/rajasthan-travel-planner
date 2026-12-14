import asyncio
from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from typing import Any, Protocol

import httpx
from pydantic import BaseModel

from app.agents import (
    budget,
    clarify,
    composer,
    experiences,
    food,
    intent,
    itinerary,
    local_intel,
    routing,
    stays,
    transport,
)
from app.agents import critic as critic_agent
from app.agents import profile as profile_agent
from app.agents import verify as verify_agent
from app.agents.dateutil_ import resolve_start_date
from app.dal.routing import road_matrix_for
from app.llm import ModelTier
from app.llm.client import LLMGateway
from app.llm.types import LLMLengthError, LLMProviderError, LLMSchemaError
from app.models.plan import BudgetLedger
from app.orchestrator.blackboard import (
    CLARIFY_MAX_ROUNDS,
    CRITIC_MAX_ROUNDS,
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
from app.settings import settings


class StateResult(BaseModel):
    next_state: str | None = None
    wait: bool = False


class EngineContext:
    """Threaded through every state handler: event bus, LLM gateway, a
    checkpoint callback so long-running states (SECTION_BUILD) can persist
    partial progress instead of losing it on crash, a DB session factory so
    real agents (Phase 4+) can query the KB through the DAL, and an optional
    HTTP client factory for the Verification Agent (Phase 5 §4.8) -- `None`
    in production (VerifyHandler opens a real `httpx.AsyncClient` per run);
    tests inject one backed by `httpx.MockTransport` so link verification
    never touches a real socket (EC-F-05/evals.md §0.2's zero-live-network
    contract, extended to VERIFY's own outbound calls)."""

    def __init__(
        self,
        bus: EventBus,
        gateway: LLMGateway,
        checkpoint: Callable[[Blackboard], Awaitable[None]],
        session_factory: Callable[[], Any] | None = None,
        http_client_factory: Callable[[], httpx.AsyncClient] | None = None,
    ) -> None:
        self.bus = bus
        self.gateway = gateway
        self.checkpoint = checkpoint
        self.session_factory = session_factory
        self.http_client_factory = http_client_factory


class StateHandler(Protocol):
    name: str

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult: ...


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
        from app.metrics import record_event

        assert ctx.session_factory is not None
        await record_event(ctx.session_factory, "clarify_questions_answered", trip_id=bb.trip_id, properties={"round": bb.clarify_round})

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
        from app.metrics import record_event

        assert ctx.session_factory is not None
        await record_event(
            ctx.session_factory, "clarify_questions_shown", trip_id=bb.trip_id,
            properties={"round": next_round, "count": len(questions)},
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


# Shared with composer/revise via app/agents/dateutil_.py -- one
# implementation, or the itinerary and the packing list could disagree
# about the trip's month.
_resolve_start_date = resolve_start_date


def _entry_exit_allows_open_jaw(profile_frozen: Any) -> bool:
    raw = (profile_frozen.fundamentals.entry_exit_prefs.value or "").lower()
    if "same" in raw or "round trip" in raw or "return to" in raw:
        return False
    return True  # default: open-jaw allowed unless the user said otherwise


# Inner budget for routing.justify()'s LLM call, kept well under
# ROUTE_SEARCH's outer wall_clock_budget_s (policies.py) so a slow response
# degrades gracefully (see the try/except in RouteSearchHandler.run below)
# instead of the outer timeout cancelling the whole handler and losing the
# already-enumerated circuit.
# 20s, inside ROUTE_SEARCH's 60s outer budget with room for the DB phase:
# a successful-but-slow Groq call measured 13.998s live (2026-07-21), so 14.0
# was cutting real successes at the wire.
ROUTE_JUSTIFY_TIMEOUT_S = 20.0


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
            # The circuit enumeration above (candidates/audits/top3) is all
            # deterministic local work -- only this one LLM call to pick
            # among them and write the why/rejected prose can run long. The
            # OUTER engine-level wall-clock timeout (policies.py) wraps this
            # entire handler, so if IT fires instead of this inner one, the
            # whole state gets cancelled mid-flight and `bb.route` (assigned
            # below) never gets set at all -- the trip then degrades to
            # COMPOSE with an empty route, i.e. the "0 cities" plan found
            # live in production. Bounding just the LLM call and falling
            # back to the best-scored candidate (routing.justify's own
            # deterministic_fallback pattern) keeps the real circuit-picking
            # work intact even when the prose generation is what's slow.
            try:
                chosen_id, why, rejected_lines, tokens = await asyncio.wait_for(
                    routing.justify(ctx.gateway, trip_id=bb.trip_id, candidates=top3, rejected_cities=rejected),
                    timeout=ROUTE_JUSTIFY_TIMEOUT_S,
                )
                bb.spend(ModelTier.GROQ_70B.value, tokens)
            except TimeoutError:
                chosen_id = top3[0].candidate_id
                why = "Selected the best-scoring circuit for your preferences (detailed reasoning was skipped -- the planning service was slow to respond)."
                rejected_lines = []
                bb.error = {"state": "ROUTE_SEARCH", "reason": "justify_skipped", "note": "degraded"}
                await ctx.bus.publish(
                    bb.trip_id,
                    NoticeEvent(
                        code="ROUTE_JUSTIFY_DEGRADED",
                        message="We picked your route, but the detailed reasoning behind it was skipped (planning service was slow).",
                    ),
                )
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


def _city_sequence_with_ids(bb: Blackboard) -> list[tuple[str, str, int]]:
    """(city_id, city_name, nights) for every routed city, in circuit order."""
    route = bb.route or {}
    city_id_by_name: dict[str, str] = route.get("city_id_by_name", {})
    nights_map: dict[str, int] = route.get("nights_per_city", {})
    return [
        (city_id_by_name[name], name, nights_map.get(name, 1))
        for name in route.get("city_sequence", [])
        if name in city_id_by_name
    ]


def _arrival_dates(city_sequence: list[tuple[str, str, int]], start_date: date) -> list[tuple[str, str, date]]:
    out: list[tuple[str, str, date]] = []
    cur = start_date
    for city_id, name, nights in city_sequence:
        out.append((city_id, name, cur))
        cur = cur + timedelta(days=max(nights, 1))
    return out


class SectionBuildHandler:
    """Every domain runs its real agent (Local Intelligence, Itinerary,
    Accommodation, Transport, Food, Experiences), independent ones
    concurrently (see WAVES). Checkpoints after each domain so a crash
    mid-build resumes without redoing already-finished domains."""

    name = "SECTION_BUILD"

    async def _build_local_intel(self, bb: Blackboard, ctx: EngineContext) -> None:
        assert ctx.session_factory is not None
        assert bb.profile_frozen is not None
        city_sequence = _city_sequence_with_ids(bb)
        if not city_sequence:
            bb.local_context = {}
            bb.candidates["local_intel"] = []
            return
        start_date = _resolve_start_date(bb.hard_constraints)
        arrivals = _arrival_dates(city_sequence, start_date)
        trip_end = arrivals[-1][2] + timedelta(days=max(city_sequence[-1][2], 1))
        crowd_tolerance = bb.profile_frozen.taste.crowd_tolerance.value
        crowd_tolerance = crowd_tolerance if crowd_tolerance is not None else 5

        async with ctx.session_factory() as session:
            bb.local_context = await local_intel.build_local_context(
                session,
                city_sequence=arrivals,
                trip_end=trip_end,
                profile_frozen=bb.profile_frozen,
                crowd_tolerance=crowd_tolerance,
            )
        # bb.local_context is the real, structured output consumed by
        # itinerary/transport/composer; this is just a short human-readable
        # summary so `local_intel` shows up in `bb.candidates` like every
        # other SECTION_BUILD domain (a shared invariant existing Phase 3
        # resume/idempotency tests already assert across all domains).
        bb.candidates["local_intel"] = [f["note"] for f in bb.local_context.get("festivals", [])]
        warning = bb.local_context.get("seasonal_warning") if bb.local_context else None
        if warning and warning not in bb.contextual_warnings:
            bb.contextual_warnings.append(warning)
            await ctx.bus.publish(bb.trip_id, NoticeEvent(code="SEASONAL_WARNING", message=warning))

    async def _build_itinerary(self, bb: Blackboard, ctx: EngineContext) -> None:
        assert ctx.session_factory is not None
        assert bb.profile_frozen is not None
        city_sequence = _city_sequence_with_ids(bb)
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

    async def _build_stays(self, bb: Blackboard, ctx: EngineContext) -> None:
        assert ctx.session_factory is not None
        assert bb.profile_frozen is not None
        city_sequence = [(cid, name) for cid, name, _n in _city_sequence_with_ids(bb)]
        if not city_sequence:
            bb.candidates["stays"] = []
            return
        start_date = _resolve_start_date(bb.hard_constraints)
        async with ctx.session_factory() as session:
            dials = profile_agent.compute_dials(bb.profile_frozen)
            recs, splurge_proposal, tokens = await stays.build_stays_section(
                session,
                ctx.gateway,
                trip_id=bb.trip_id,
                city_sequence=city_sequence,
                profile_frozen=bb.profile_frozen,
                taste_vector=bb.taste_vector,
                dials=dials,
                hard_constraints=bb.hard_constraints,
                month=start_date.month,
            )
        bb.spend(ModelTier.GROQ_70B.value, tokens)
        bb.candidates["stays"] = [r.model_dump(mode="json") for r in recs]
        if splurge_proposal is not None:
            bb.candidates["stays_splurge_proposal"] = [
                f"{splurge_proposal.stay.name} ({splurge_proposal.city_name}): {splurge_proposal.reason}"
            ]

    async def _build_transport(self, bb: Blackboard, ctx: EngineContext) -> None:
        assert ctx.session_factory is not None
        assert bb.profile_frozen is not None
        city_sequence = _city_sequence_with_ids(bb)
        if not city_sequence:
            bb.candidates["transport"] = []
            return
        start_date = _resolve_start_date(bb.hard_constraints)
        async with ctx.session_factory() as session:
            road_hours = await road_matrix_for(session, [cid for cid, _n, _nights in city_sequence])
            legs, checklist, intracity_defaults, tokens = await transport.build_transport_section(
                session,
                ctx.gateway,
                trip_id=bb.trip_id,
                city_sequence=city_sequence,
                start_date=start_date,
                profile_frozen=bb.profile_frozen,
                hard_constraints=bb.hard_constraints,
                road_hours=road_hours,
            )
        bb.spend(ModelTier.GROQ_70B.value, tokens)
        bb.candidates["transport"] = [leg.model_dump(mode="json") for leg in legs]
        bb.transport_intracity_defaults = intracity_defaults
        # `checklist` entries are already {"task", "book_by", "kb_id"} dicts
        # (see transport.build_booking_checklist's docstring) -- kb_id must
        # survive here so composer's dedupe can later match this stage's
        # coarse experience-booking-window estimate against Experiences'
        # more precise one for the same KB entity.
        bb.booking_checklist.extend(checklist)

        last_user_msg = next((t.content for t in reversed(bb.conversation) if t.role == "user"), None)
        pow_note = transport.check_palace_on_wheels_feasibility(last_user_msg, bb.hard_constraints.get("trip_duration"))
        if pow_note and pow_note not in bb.contextual_warnings:
            bb.contextual_warnings.append(pow_note)

    async def _build_food(self, bb: Blackboard, ctx: EngineContext) -> None:
        assert ctx.session_factory is not None
        assert bb.profile_frozen is not None
        itinerary_days = bb.candidates.get("itinerary", [])
        if not itinerary_days:
            bb.candidates["food"] = []
            return
        dietary = list(bb.hard_constraints.get("dietary") or [])
        street_adventurousness = bb.profile_frozen.party.street_food_adventurousness.value
        async with ctx.session_factory() as session:
            dials = profile_agent.compute_dials(bb.profile_frozen)
            meals_by_day, tokens = await food.build_food_section(
                session,
                ctx.gateway,
                trip_id=bb.trip_id,
                itinerary_days=itinerary_days,
                dietary=dietary,
                street_adventurousness=street_adventurousness,
                taste_vector=bb.taste_vector,
                dials=dials,
            )
        bb.spend(ModelTier.GROQ_70B.value, tokens)
        all_meals: list[dict] = []
        for day in itinerary_days:
            picks = meals_by_day.get(day["day_number"])
            if picks:
                day["meals"] = [p.model_dump(mode="json") for p in picks]
                all_meals.extend(day["meals"])
        bb.candidates["itinerary"] = itinerary_days
        bb.candidates["food"] = all_meals

    async def _build_experiences(self, bb: Blackboard, ctx: EngineContext) -> None:
        assert ctx.session_factory is not None
        assert bb.profile_frozen is not None
        itinerary_days = bb.candidates.get("itinerary", [])
        if not itinerary_days or not bb.itinerary_working:
            bb.candidates["experiences"] = []
            return
        async with ctx.session_factory() as session:
            dials = profile_agent.compute_dials(bb.profile_frozen)
            updated_days, checklist_entries, exclusions, exp_tokens = await experiences.build_experiences_section(
                session,
                ctx.gateway,
                trip_id=bb.trip_id,
                itinerary_days=itinerary_days,
                itinerary_working=bb.itinerary_working,
                profile_frozen=bb.profile_frozen,
                taste_vector=bb.taste_vector,
                dials=dials,
            )
        bb.spend(ModelTier.GROQ_70B.value, exp_tokens)
        filled_names = self._newly_filled_names(itinerary_days, updated_days)
        bb.candidates["itinerary"] = updated_days
        bb.candidates["experiences"] = filled_names
        for entry in checklist_entries:
            bb.booking_checklist.append({
                "task": entry["task"],
                "book_by": entry["book_by"].isoformat(),
                "kb_id": entry.get("kb_id"),
            })
        if exclusions:
            bb.candidates["experiences_ethics_exclusions"] = [f"{n.entity_name}: {n.reason}" for n in exclusions]

    @staticmethod
    def _newly_filled_names(before: list[dict], after: list[dict]) -> list[str]:
        """Names of activities the Experiences Agent turned from a free
        block into a real pick -- surfaced in bb.candidates["experiences"]
        purely so this domain shows up there like every other one (a shared
        invariant existing resume/idempotency tests assert across all
        SECTION_BUILD domains)."""
        before_by_day = {d["day_number"]: d for d in before}
        names: list[str] = []
        for day in after:
            before_day = before_by_day.get(day["day_number"])
            if before_day is None:
                continue
            before_acts = {(a["time_block"], a["name"]) for a in before_day.get("activities", [])}
            for act in day.get("activities", []):
                if (act["time_block"], act["name"]) not in before_acts and not act.get("is_free_block"):
                    names.append(act["name"])
        return names

    # Domains in one wave touch disjoint blackboard fields and run
    # concurrently; a wave starts only when the previous one is finished.
    # itinerary/stays/transport only read the frozen route + profile; food
    # reads the itinerary's days; experiences reads the days food annotated.
    # Sequential, this state was the long pole of every plan (~6 minutes on
    # the Groq free tier).
    WAVES: tuple[tuple[str, ...], ...] = (
        ("local_intel",),
        ("itinerary", "stays", "transport"),
        ("food",),
        ("experiences",),
    )

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        handlers: dict[str, Callable[[Blackboard, EngineContext], Awaitable[None]]] = {
            "local_intel": self._build_local_intel,
            "itinerary": self._build_itinerary,
            "stays": self._build_stays,
            "transport": self._build_transport,
            "food": self._build_food,
            "experiences": self._build_experiences,
        }
        assert sorted(d for w in self.WAVES for d in w) == sorted(SECTION_BUILD_DOMAINS)
        for wave in self.WAVES:
            pending = [d for d in wave if d not in bb.section_build_progress]
            if not pending:
                continue
            for domain in pending:
                await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent=domain, message=f"Building {domain}..."))
            outcomes = await asyncio.gather(*(handlers[d](bb, ctx) for d in pending), return_exceptions=True)
            # Results are published and checkpointed in the fixed domain
            # order, whatever order the calls finished in, so the event
            # stream and the saved blackboard stay deterministic (INV-4).
            # A crash mid-wave redoes at most that wave's domains.
            deferred: BaseException | None = None
            for domain, outcome in zip(pending, outcomes, strict=True):
                if isinstance(outcome, (LLMProviderError, LLMSchemaError, LLMLengthError)):
                    await self._mark_degraded(bb, ctx, domain)
                    continue
                if isinstance(outcome, BaseException):
                    # BudgetExhausted keeps its pause-until-reset meaning
                    # (EC-F-15), and any other error propagates as before --
                    # after the domains that did finish are saved.
                    deferred = deferred or outcome
                    continue
                await self._mark_ready(bb, ctx, domain)
            if deferred is not None:
                raise deferred
        return StateResult(next_state="BUDGET_RECONCILE")

    async def _mark_degraded(self, bb: Blackboard, ctx: EngineContext, domain: str) -> None:
        # (The failing call's exact error is already recorded in the
        # llm_calls table by the gateway's logging hook.)
        # One section's LLM failure must not abort the whole build. Seen live
        # 2026-07-21: the food agent's LLMLengthError escaped this loop,
        # run_state degraded the entire state to COMPOSE, and stays/transport/
        # experiences never ran while BUDGET_RECONCILE/CRITIC_LOOP/VERIFY were
        # skipped outright. Skip just this section, visibly, and keep building.
        flag = f"section_{domain}_degraded"
        if flag not in bb.quality_flags:
            bb.quality_flags.append(flag)
        bb.candidates.setdefault(domain, [])
        await ctx.bus.publish(
            bb.trip_id,
            NoticeEvent(
                code="SECTION_DEGRADED",
                message=f"The {domain} section hit a provider problem and was skipped -- the rest of the plan continues without it.",
            ),
        )
        bb.section_build_progress.append(domain)
        await ctx.checkpoint(bb)

    async def _mark_ready(self, bb: Blackboard, ctx: EngineContext, domain: str) -> None:
        if domain == "itinerary":
            content = f"{len(bb.candidates.get('itinerary', []))} days planned"
        elif domain == "local_intel":
            content = f"{len(bb.local_context.get('festivals', [])) if bb.local_context else 0} local notices found"
        else:
            content = f"{len(bb.candidates.get(domain, []))} item(s) ready"
        await ctx.bus.publish(bb.trip_id, SectionReadyEvent(path=domain, content=content))
        bb.section_build_progress.append(domain)
        await ctx.checkpoint(bb)


class BudgetReconcileHandler:
    """Phase 5 §4.6: pure-code ledger math (categories, contingency,
    per-day burn, cash-vs-card), conflict arbitration against a stated cap
    (re-invokes the Accommodation Agent with a tightened band, EC-D-04), one
    LLM call to phrase the summary + levers."""

    name = "BUDGET_RECONCILE"

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        assert ctx.session_factory is not None
        assert bb.profile_frozen is not None
        route = bb.route or {}
        city_sequence: list[str] = route.get("city_sequence", [])
        nights_per_city: dict[str, int] = route.get("nights_per_city", {})
        city_id_by_name: dict[str, str] = route.get("city_id_by_name", {})

        if not city_sequence:
            bb.ledger = BudgetLedger(rationale="No routed cities to budget for.", total_estimated=0.0).model_dump(mode="json")
            await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="budget_reconcile", message="Nothing to budget for yet."))
            return StateResult(next_state="CRITIC_LOOP")

        start_date = _resolve_start_date(bb.hard_constraints)
        async with ctx.session_factory() as session:
            dials = profile_agent.compute_dials(bb.profile_frozen)
            result = await budget.build_budget_section(
                session,
                ctx.gateway,
                trip_id=bb.trip_id,
                stays=bb.candidates.get("stays", []),
                transport_legs=bb.candidates.get("transport", []),
                meals=bb.candidates.get("food", []),
                itinerary_days=bb.candidates.get("itinerary", []),
                city_sequence=city_sequence,
                nights_per_city=nights_per_city,
                city_id_by_name=city_id_by_name,
                profile_frozen=bb.profile_frozen,
                taste_vector=bb.taste_vector,
                dials=dials,
                hard_constraints=bb.hard_constraints,
                month=start_date.month,
                local_context=bb.local_context,
            )
        bb.spend(ModelTier.GROQ_70B.value, result.tokens)
        # Arbitration may have re-picked a cheaper stay for one or more
        # cities -- the ledger and the plan must agree, so this is the
        # canonical `stays` candidates going forward.
        bb.candidates["stays"] = result.stays_after_arbitration
        bb.ledger = result.ledger.model_dump(mode="json")
        bb.candidates["budget_arbitration"] = [step.note for step in result.arbitration_log]
        if result.over_budget:
            await ctx.bus.publish(
                bb.trip_id,
                NoticeEvent(
                    code="BUDGET_OVER_CAP",
                    message="This plan currently runs over your stated budget -- see the ledger for the honest gap and levers to close it.",
                ),
            )
        await ctx.bus.publish(
            bb.trip_id, AgentStatusEvent(agent="budget_reconcile", message=(result.ledger.rationale or "Budget ledger ready.")[:280])
        )
        return StateResult(next_state="CRITIC_LOOP")


class CriticLoopHandler:
    """Phase 5 §4.7: the only OpenAI consumer. Builds an ephemeral draft
    (pure code, `composer.assemble`) each round, has the Taste Critic score
    it against the frozen profile + rubric, routes every valid finding's
    `target_path` to the owning agent for a real, bounded re-run (blockers +
    majors; minors are logged only), and loops (<= CRITIC_MAX_ROUNDS) until
    no blockers remain or the round/spend cap is hit. Provider-down/timeout
    already degrades to VERIFY with an `unreviewed` note via
    app/orchestrator/policies.py -- this handler doesn't need its own
    try/except for that (EC-F-12)."""

    name = "CRITIC_LOOP"

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        bb.critic_round += 1
        assert ctx.session_factory is not None
        assert bb.profile_frozen is not None

        if bb.critic_spend_usd >= critic_agent.PER_PLAN_SPEND_CAP_USD:
            bb.error = {"state": "CRITIC_LOOP", "reason": "spend_cap", "note": "unreviewed"}
            await ctx.bus.publish(bb.trip_id, NoticeEvent(code="CRITIC_SPEND_CAP", message="Quality review skipped -- per-plan review budget reached; plan marked unreviewed."))
            return StateResult(next_state="VERIFY")

        draft = composer.assemble(bb)
        if not draft.days and not draft.stays:
            # Nothing to review (e.g. a KB gap left the route/itinerary
            # empty) -- skip the call rather than spend a token reviewing
            # nothing, same "skip when there's no real content" convention
            # every other Phase 5 agent already follows.
            await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="critic", message="Nothing to review yet."))
            return StateResult(next_state="VERIFY")

        findings, tokens, cost = await critic_agent.review(
            ctx.gateway, trip_id=bb.trip_id, profile_frozen=bb.profile_frozen, draft=draft, round_number=bb.critic_round
        )
        bb.spend(ModelTier.OPENAI_MINI.value, tokens)
        bb.critic_spend_usd += cost

        if not findings:
            bb.critic_findings.append({"round": bb.critic_round, "findings": [], "note": "clean pass, no findings"})
            await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="critic", message="Quality review: no issues found."))
            return StateResult(next_state="VERIFY")

        routed, dropped = critic_agent.route_findings(findings)
        for f in dropped:
            bb.critic_findings.append({"round": bb.critic_round, "outcome": "dropped_invalid_path", **f.model_dump()})

        route = bb.route or {}
        start_date = _resolve_start_date(bb.hard_constraints)
        async with ctx.session_factory() as session:
            dials = profile_agent.compute_dials(bb.profile_frozen)
            apply_result = await critic_agent.apply_routed_findings(
                session, ctx.gateway, trip_id=bb.trip_id, routed=routed,
                itinerary_days=bb.candidates.get("itinerary", []), itinerary_working=bb.itinerary_working,
                stays=bb.candidates.get("stays", []), city_id_by_name=route.get("city_id_by_name", {}),
                profile_frozen=bb.profile_frozen, taste_vector=bb.taste_vector, dials=dials,
                hard_constraints=bb.hard_constraints, month=start_date.month,
            )
        bb.spend(ModelTier.GROQ_70B.value, apply_result.tokens)
        bb.candidates["itinerary"] = apply_result.itinerary_days
        bb.candidates["stays"] = apply_result.stays

        for f in findings:
            if f in dropped:
                continue
            outcome = "cleared" if f in apply_result.cleared else ("attempted_not_cleared" if f in apply_result.attempted_not_cleared else "logged_only")
            bb.critic_findings.append({"round": bb.critic_round, "outcome": outcome, **f.model_dump()})

        blockers_this_round = [f for f in findings if f.severity == "blocker" and f not in dropped]
        remaining_blockers = [f for f in findings if f.severity == "blocker" and f not in apply_result.cleared and f not in dropped]
        remaining_majors = [f for f in findings if f.severity == "major" and f not in apply_result.cleared and f not in dropped]
        await ctx.bus.publish(
            bb.trip_id,
            AgentStatusEvent(agent="critic", message=f"Round {bb.critic_round}: {len(findings)} finding(s), {len(apply_result.cleared)} addressed."),
        )

        # Any blocker this round -- cleared or not -- earns a confirming
        # next pass (up to the round cap): "blockers must clear" means the
        # critic itself signs off on a clean re-review, not that the
        # re-run agent self-certifies its own fix.
        if blockers_this_round and bb.critic_round < CRITIC_MAX_ROUNDS:
            return StateResult(next_state="CRITIC_LOOP")

        # EC-F-11: blockers persisting after the loop ends ship visibly,
        # never silently and never in an infinite loop.
        # Keep SECTION_BUILD's `section_<domain>_degraded` flags: this used to
        # overwrite the list, so a plan with a skipped section lost the only
        # record of it once the critic ran.
        critic_flags = [f"{f.dimension} ({f.target_path}): {f.issue}" for f in remaining_blockers + remaining_majors]
        bb.quality_flags = [f for f in bb.quality_flags if f.startswith("section_")] + critic_flags
        if critic_flags:
            await ctx.bus.publish(
                bb.trip_id,
                NoticeEvent(code="CRITIC_QUALITY_FLAGS", message=f"{len(critic_flags)} quality note(s) remain after review -- visible in the plan's reasoning."),
            )
        return StateResult(next_state="VERIFY")


class VerifyHandler:
    """Phase 5 §4.8: pure code, no LLM. Fact-checks every outgoing link
    across whatever SECTION_BUILD/BUDGET_RECONCILE/CRITIC_LOOP produced
    (async pool, 15s wall-clock budget, domain circuit breaker) before
    anything ships -- dead links are replaced-or-stripped + flagged, never
    left dangling; whatever doesn't finish in time ships `unverified`,
    never blocks the plan (EC-G-04)."""

    name = "VERIFY"

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        stays = bb.candidates.get("stays", [])
        transport_legs = bb.candidates.get("transport", [])
        links = verify_agent.collect_links_from_candidates(stays, transport_legs)
        if ctx.http_client_factory is not None:
            async with ctx.http_client_factory() as client:
                results = await verify_agent.verify_links(links, client=client)
        else:
            results = await verify_agent.verify_links(links)
        stays, transport_legs, node_status = verify_agent.apply_verification(stays, transport_legs, results)
        bb.candidates["stays"] = stays
        bb.candidates["transport"] = transport_legs

        checked = sum(1 for r in results.values() if r.status != verify_agent.UNVERIFIED)
        coverage_pct = round(100 * checked / len(results), 1) if results else 100.0
        dead_count = sum(1 for r in results.values() if r.status == verify_agent.DEAD)
        bb.verification = {
            "node_status": node_status,
            "total_links": len(results),
            "checked": checked,
            "coverage_pct": coverage_pct,
            "dead_count": dead_count,
            "price_recheck_enabled": settings.ENABLE_OTA_SCRAPE,
        }
        message = (
            f"Verified {checked}/{len(results)} link(s) ({coverage_pct}% coverage)." if results else "No outgoing links to verify yet."
        )
        await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="verify", message=message))
        if results and coverage_pct < 100.0:
            await ctx.bus.publish(
                bb.trip_id,
                NoticeEvent(
                    code="VERIFICATION_PARTIAL",
                    message=f"Link verification finished at {coverage_pct}% coverage within its time budget -- the remainder is flagged unverified, not blocked.",
                ),
            )
        return StateResult(next_state="COMPOSE")


# Inner budget for composer.polish()'s LLM call, kept well under COMPOSE's
# outer wall_clock_budget_s=75.0 (policies.py). COMPOSE has no on_timeout
# override there (defaults to "fail"), by design -- every other state
# degrades FORWARD to COMPOSE, so a hard-failed COMPOSE means the trip's
# fully-assembled plan (composer.assemble(bb), already computed above,
# deterministic) is thrown away with nothing to degrade forward TO. A slow
# (not erroring) polish call used to fall through to that outer timeout
# uncaught -- found live in production. Routing it through the SAME
# except-and-skip-polish path already used for provider errors below fixes
# it without touching the outer policy or the hallucination gate.
COMPOSE_POLISH_TIMEOUT_S = 55.0


class ComposeHandler:
    """Phase 4 §4.6/§4.7: assemble the PlanDocument, one LLM polish call,
    then the hallucination gate before the trip is allowed to reach DONE."""

    name = "COMPOSE"

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        plan = composer.assemble(bb)
        try:
            plan, tokens = await asyncio.wait_for(
                composer.polish(ctx.gateway, trip_id=bb.trip_id, plan=plan), timeout=COMPOSE_POLISH_TIMEOUT_S
            )
            bb.spend(ModelTier.GROQ_70B.value, tokens)
        except (LLMProviderError, LLMSchemaError, LLMLengthError, TimeoutError):
            # EC-F-05: post-freeze, a provider outage must never kill the
            # trip. Every other post-freeze state degrades FORWARD to
            # COMPOSE -- so COMPOSE itself has to be able to finish without
            # the LLM: the assembled plan is already complete and
            # deterministic, only the tone-polish prose is lost. Ship it
            # degraded and say so (INV-3). Deliberately NOT caught here:
            # BudgetExhausted (pause + auto-resume at quota reset produces
            # the full plan instead, EC-F-04) and FixtureMissing (a replay
            # gap must fail loudly, EC-F-07/EV-P3-07).
            bb.error = {"state": "COMPOSE", "reason": "polish_skipped", "note": "degraded"}
            await ctx.bus.publish(
                bb.trip_id,
                NoticeEvent(
                    code="COMPOSE_DEGRADED",
                    message="The final tone-polish step was skipped (planning service unreachable or slow to respond) -- your plan is complete, just less lyrical.",
                ),
            )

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

from collections.abc import Awaitable, Callable
from typing import Protocol

from pydantic import BaseModel

from app.llm import LLMResult, ModelTier
from app.llm.client import LLMGateway
from app.llm.stub_schemas import StubEchoResult
from app.models.plan import PlanDocument, TripAtAGlance
from app.orchestrator.blackboard import SECTION_BUILD_DOMAINS, Blackboard, Question
from app.orchestrator.bus import EventBus
from app.orchestrator.events import (
    AgentStatusEvent,
    PlanDeltaEvent,
    QuestionEvent,
    QuestionItem,
    SectionReadyEvent,
)


class StateResult(BaseModel):
    next_state: str | None = None
    wait: bool = False


class EngineContext:
    """Threaded through every state handler: event bus, LLM gateway, and a
    checkpoint callback so long-running states (SECTION_BUILD) can persist
    partial progress instead of losing it on crash."""

    def __init__(
        self,
        bus: EventBus,
        gateway: LLMGateway,
        checkpoint: Callable[[Blackboard], Awaitable[None]],
    ) -> None:
        self.bus = bus
        self.gateway = gateway
        self.checkpoint = checkpoint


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
    name = "INTAKE"

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="intake", message="Reading your request..."))
        last_user_msg = next((t.content for t in reversed(bb.conversation) if t.role == "user"), "")
        result = await _stub_call(ctx, bb, "intake", {"message": last_user_msg})
        await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="intake", message=result.data.note))
        return StateResult(next_state="CLARIFY")


class ClarifyHandler:
    """Stub asks exactly one round of clarifying questions, then proceeds.
    The engine independently enforces the ≤2-round structural cap."""

    name = "CLARIFY"

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        result = await _stub_call(ctx, bb, "clarify", {"round": bb.clarify_round})

        if bb.clarify_round >= 1:
            await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="clarify", message=result.data.note))
            return StateResult(next_state="PROFILE_FREEZE")

        bb.clarify_round += 1
        question = Question(
            id=f"clarify-r{bb.clarify_round}",
            text="Do you already have travel dates, or should we suggest a season?",
            quick_options=["I have dates", "Flexible", "Not sure yet"],
        )
        bb.pending_questions = [question]
        await ctx.bus.publish(
            bb.trip_id,
            QuestionEvent(
                round=bb.clarify_round,
                questions=[QuestionItem(id=question.id, text=question.text, quick_options=question.quick_options)],
            ),
        )
        return StateResult(wait=True)


class ProfileFreezeHandler:
    name = "PROFILE_FREEZE"

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        result = await _stub_call(ctx, bb, "profile_freeze")
        await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="profile_freeze", message=result.data.note))
        return StateResult(next_state="ROUTE_SEARCH")


class RouteSearchHandler:
    name = "ROUTE_SEARCH"

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="route_search", message="Scouting the circuit..."))
        result = await _stub_call(ctx, bb, "route_search")
        bb.route = {"note": result.data.note, "city_sequence": ["Jaipur", "Udaipur", "Jodhpur"]}
        await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent="route_search", message=result.data.note))
        return StateResult(next_state="SECTION_BUILD")


class SectionBuildHandler:
    """KB-parallel in the real design, LLM-serial here: one stub call per domain.
    Checkpoints after each domain so a crash mid-build resumes without redoing
    already-finished domains."""

    name = "SECTION_BUILD"

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        for domain in SECTION_BUILD_DOMAINS:
            if domain in bb.section_build_progress:
                continue
            await ctx.bus.publish(bb.trip_id, AgentStatusEvent(agent=domain, message=f"Building {domain}..."))
            result = await _stub_call(ctx, bb, domain)
            bb.candidates[domain] = [result.data.note]
            bb.section_build_progress.append(domain)
            await ctx.bus.publish(bb.trip_id, SectionReadyEvent(path=domain, content=result.data.note))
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
    name = "COMPOSE"

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        result = await _stub_call(ctx, bb, "compose")
        plan = PlanDocument(
            plan_version=1,
            at_a_glance=TripAtAGlance(
                trip_theme=result.data.note,
                city_sequence=(bb.route or {}).get("city_sequence", []),
            ),
        )
        bb.draft_plan = plan
        await ctx.bus.publish(
            bb.trip_id,
            PlanDeltaEvent(json_patch=[{"op": "replace", "path": "/", "value": plan.model_dump(mode="json")}]),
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

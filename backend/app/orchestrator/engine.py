import asyncio
import random
from collections import defaultdict
from datetime import datetime

from app.db.models import Trip
from app.llm.client import LLMGateway
from app.llm.types import (
    BudgetExhausted,
    LLMLengthError,
    LLMProviderError,
    LLMSchemaError,
)
from app.orchestrator.blackboard import (
    CLARIFY_MAX_ROUNDS,
    CRITIC_MAX_ROUNDS,
    TERMINAL_STATES,
    Blackboard,
    ConversationTurn,
)
from app.orchestrator.bus import EventBus, get_default_bus
from app.orchestrator.events import AgentStatusEvent, DoneEvent, ErrorEvent, NoticeEvent
from app.orchestrator.persistence import (
    SessionFactory,
    load_checkpoint,
    save_checkpoint,
)
from app.orchestrator.policies import FailurePolicy, policy_for
from app.orchestrator.revalidation import revalidate_on_resume
from app.orchestrator.states import (
    STATE_TABLE,
    EngineContext,
    StateHandler,
    StateResult,
)

# EC-F-08/EC-I-10: serializes submit_message() per trip so a revision that
# arrives while a run is already in flight for that trip queues behind it
# instead of racing on the same checkpoint row.
_trip_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


async def _handle_timeout(state_name: str, bb: Blackboard, ctx: EngineContext, policy: FailurePolicy) -> StateResult:
    if policy.on_timeout == "pause":
        await ctx.bus.publish(
            bb.trip_id,
            NoticeEvent(
                code="STATE_TIMEOUT",
                message=policy.degrade_note or f"{state_name} is taking longer than expected; will retry shortly.",
            ),
        )
        return StateResult(wait=True)
    degrade = policy.on_timeout == "degrade" and policy.degrade_to
    await ctx.bus.publish(
        bb.trip_id,
        ErrorEvent(
            code="STATE_TIMEOUT",
            message=f"{state_name} exceeded its time budget" + ("; degrading." if degrade else "."),
            recoverable=bool(degrade),
        ),
    )
    if degrade:
        bb.error = {"state": state_name, "reason": "timeout", "note": policy.degrade_note}
        return StateResult(next_state=policy.degrade_to)
    return StateResult(next_state="FAILED")


async def _handle_budget_exhausted(state_name: str, bb: Blackboard, ctx: EngineContext, error: Exception) -> StateResult:
    """EC-F-04: a daily cap is a transient, universal condition -- never a
    reason to kill the trip. Pause in place (state unchanged, resumable) and
    tell the client an honest ETA instead of failing."""
    reset_at = getattr(error, "reset_at", None)
    resume_at_iso = reset_at.isoformat() if isinstance(reset_at, datetime) else None
    eta_note = f"resumes at {resume_at_iso}" if resume_at_iso else "resumes once quota resets"
    await ctx.bus.publish(
        bb.trip_id,
        NoticeEvent(
            code="BUDGET_EXHAUSTED",
            message=f"We've hit today's free-tier ceiling -- your plan {eta_note}.",
            resume_at=resume_at_iso,
        ),
    )
    bb.error = {"state": state_name, "reason": "budget_exhausted", "note": str(error), "resume_at": resume_at_iso}
    return StateResult(wait=True)


async def _handle_provider_error(
    state_name: str, bb: Blackboard, ctx: EngineContext, policy: FailurePolicy, error: Exception
) -> StateResult:
    if policy.on_provider_down == "pause":
        await ctx.bus.publish(
            bb.trip_id,
            NoticeEvent(
                code="PROVIDER_DOWN",
                message=policy.degrade_note or "we couldn't reach the planning service; your progress is saved.",
            ),
        )
        bb.error = {"state": state_name, "reason": "provider_down", "note": policy.degrade_note}
        return StateResult(wait=True)
    recoverable = policy.on_provider_down == "degrade" and policy.degrade_to is not None
    await ctx.bus.publish(bb.trip_id, ErrorEvent(code="PROVIDER_DOWN", message=str(error), recoverable=recoverable))
    if recoverable:
        bb.error = {"state": state_name, "reason": "provider_down", "note": policy.degrade_note}
        return StateResult(next_state=policy.degrade_to)
    return StateResult(next_state="FAILED")


async def _handle_schema_error(
    state_name: str, bb: Blackboard, ctx: EngineContext, policy: FailurePolicy, error: Exception
) -> StateResult:
    recoverable = policy.degrade_to is not None
    await ctx.bus.publish(bb.trip_id, ErrorEvent(code="SCHEMA_ERROR", message=str(error), recoverable=recoverable))
    if recoverable:
        bb.error = {"state": state_name, "reason": "schema_error", "note": str(error)}
        return StateResult(next_state=policy.degrade_to)
    return StateResult(next_state="FAILED")


async def _handle_length_error(
    state_name: str, bb: Blackboard, ctx: EngineContext, policy: FailurePolicy, error: Exception
) -> StateResult:
    """EC-F-14: the gateway already tried one compaction retry (see
    app/llm/client.py::_complete_with_compaction); a second length failure
    falls through to this state's ordinary failure policy."""
    recoverable = policy.degrade_to is not None
    await ctx.bus.publish(bb.trip_id, ErrorEvent(code="LENGTH_ERROR", message=str(error), recoverable=recoverable))
    if recoverable:
        bb.error = {"state": state_name, "reason": "length_error", "note": str(error)}
        return StateResult(next_state=policy.degrade_to)
    return StateResult(next_state="FAILED")


def _apply_structural_bounds(state_name: str, bb: Blackboard, result: StateResult) -> StateResult:
    """CLARIFY/CRITIC_LOOP may never exceed their round caps, regardless of
    what a (possibly future, non-stub) handler decides."""
    if state_name == "CLARIFY" and result.wait and bb.clarify_round > CLARIFY_MAX_ROUNDS:
        bb.pending_questions = None
        return StateResult(next_state="PROFILE_FREEZE")
    if state_name == "CRITIC_LOOP" and result.next_state == "CRITIC_LOOP" and bb.critic_round >= CRITIC_MAX_ROUNDS:
        return StateResult(next_state="VERIFY")
    return result


async def run_state(state_name: str, handler: StateHandler, bb: Blackboard, ctx: EngineContext) -> StateResult:
    policy = policy_for(state_name)
    attempt = 0
    while True:
        attempt += 1
        try:
            result = await asyncio.wait_for(handler.run(bb, ctx), timeout=policy.wall_clock_budget_s)
            return _apply_structural_bounds(state_name, bb, result)
        except TimeoutError:
            return await _handle_timeout(state_name, bb, ctx, policy)
        except BudgetExhausted as e:
            return await _handle_budget_exhausted(state_name, bb, ctx, e)
        except LLMProviderError as e:
            if attempt <= policy.max_retries:
                await ctx.bus.publish(
                    bb.trip_id,
                    AgentStatusEvent(agent=state_name.lower(), message="Provider hiccup, still thinking..."),
                )
                base = policy.backoff_base_s * (2 ** (attempt - 1))
                await asyncio.sleep(base + random.uniform(0, base * 0.25))
                continue
            return await _handle_provider_error(state_name, bb, ctx, policy, e)
        except LLMSchemaError as e:
            return await _handle_schema_error(state_name, bb, ctx, policy, e)
        except LLMLengthError as e:
            return await _handle_length_error(state_name, bb, ctx, policy, e)


async def run_until_wait(bb: Blackboard, ctx: EngineContext, session_factory: SessionFactory) -> Blackboard:
    while bb.state not in TERMINAL_STATES:
        current_state = bb.state
        handler = STATE_TABLE.get(current_state)
        if handler is None:
            bb.error = {"state": current_state, "reason": "no_handler", "note": f"no handler for {current_state}"}
            bb.record_transition("FAILED")
            await save_checkpoint(session_factory, bb)
            break

        result = await run_state(current_state, handler, bb, ctx)

        if result.wait:
            await save_checkpoint(session_factory, bb)
            return bb

        bb.record_transition(result.next_state or "FAILED")
        await save_checkpoint(session_factory, bb)

        if bb.state == "DONE":
            plan_version = bb.draft_plan.plan_version if bb.draft_plan else 1
            await ctx.bus.publish(bb.trip_id, DoneEvent(plan_version=plan_version))
        elif bb.state == "FAILED":
            note = (bb.error or {}).get("note") or "Plan generation failed."
            await ctx.bus.publish(bb.trip_id, ErrorEvent(code="FAILED", message=note, recoverable=False))

    return bb


def _make_context(
    session_factory: SessionFactory, bus: EventBus | None, gateway: LLMGateway | None
) -> EngineContext:
    from app.llm import get_default_gateway

    bus = bus or get_default_bus()
    gateway = gateway or get_default_gateway()

    async def checkpoint(bb: Blackboard) -> None:
        await save_checkpoint(session_factory, bb)

    return EngineContext(bus=bus, gateway=gateway, checkpoint=checkpoint, session_factory=session_factory)


def _default_session_factory() -> SessionFactory:
    from app.db.session import async_session_maker

    return async_session_maker


async def start_trip(
    trip_id: str,
    first_message: str,
    *,
    bus: EventBus | None = None,
    gateway: LLMGateway | None = None,
    session_factory: SessionFactory | None = None,
) -> Blackboard:
    session_factory = session_factory or _default_session_factory()
    async with session_factory() as session:
        if await session.get(Trip, trip_id) is None:
            session.add(Trip(id=trip_id))
            await session.commit()
    bb = Blackboard(trip_id=trip_id, conversation=[ConversationTurn(role="user", content=first_message)])
    ctx = _make_context(session_factory, bus, gateway)
    await save_checkpoint(session_factory, bb)
    # EC-F-06/EC-F-08: same per-trip lock as resume()/submit_message() -- a
    # revision arriving the instant a trip starts must still serialize behind
    # this run rather than racing it for the checkpoint row.
    async with _trip_locks[trip_id]:
        return await run_until_wait(bb, ctx, session_factory)


async def resume(
    trip_id: str,
    *,
    bus: EventBus | None = None,
    gateway: LLMGateway | None = None,
    session_factory: SessionFactory | None = None,
) -> Blackboard:
    session_factory = session_factory or _default_session_factory()
    async with _trip_locks[trip_id]:
        bb = await load_checkpoint(session_factory, trip_id)
        if bb is None:
            raise ValueError(f"no checkpoint for trip {trip_id}")
        ctx = _make_context(session_factory, bus, gateway)
        await revalidate_on_resume(bb, ctx.bus)
        return await run_until_wait(bb, ctx, session_factory)


def apply_revision(trip_id: str, message: str) -> str:
    """Maps edit intents to re-entry states. The real intent-classification
    mapping lands in Phase 5; this stub always re-enters at SECTION_BUILD."""
    return "SECTION_BUILD"


async def submit_message(
    trip_id: str,
    message: str,
    *,
    idempotency_key: str | None = None,
    bus: EventBus | None = None,
    gateway: LLMGateway | None = None,
    session_factory: SessionFactory | None = None,
) -> Blackboard:
    """EC-F-08: a message arriving while this trip's generation is already
    running (any entrypoint -- start_trip/resume/submit_message) serializes
    behind it via the per-trip lock, instead of racing it for the checkpoint
    row. EC-I-10: a duplicate delivery carrying an `idempotency_key` already
    seen for this trip is a no-op -- returns the current state without
    re-running anything or spending tokens again."""
    session_factory = session_factory or _default_session_factory()
    async with _trip_locks[trip_id]:
        bb = await load_checkpoint(session_factory, trip_id)
        if bb is None:
            raise ValueError(f"no checkpoint for trip {trip_id}")

        if idempotency_key is not None and idempotency_key in bb.processed_message_keys:
            return bb

        ctx = _make_context(session_factory, bus, gateway)
        await revalidate_on_resume(bb, ctx.bus)

        bb.conversation.append(ConversationTurn(role="user", content=message))
        if idempotency_key is not None:
            bb.processed_message_keys[idempotency_key] = bb.state

        if bb.state == "CLARIFY" and bb.pending_questions is not None:
            bb.pending_questions = None
        elif bb.state in TERMINAL_STATES:
            target = apply_revision(trip_id, message)
            bb.record_transition(target)

        return await run_until_wait(bb, ctx, session_factory)

import asyncio
import random
import weakref
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime

import httpx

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
from app.orchestrator.revise import handle_revision
from app.orchestrator.states import (
    STATE_TABLE,
    EngineContext,
    StateHandler,
    StateResult,
)

# EC-F-08/EC-I-10: serializes submit_message() per trip so a revision that
# arrives while a run is already in flight for that trip queues behind it
# instead of racing on the same checkpoint row.
#
# Keyed per running event loop: an asyncio.Lock awaited on a different loop
# than it was first used on raises "attached to a different loop". A plain
# module-level dict leaks locks across loops (e.g. one per test in a suite
# where each test runs its own loop); the WeakKeyDictionary lets a closed
# loop's locks be garbage-collected with it.
_trip_locks_by_loop: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Lock]]" = (
    weakref.WeakKeyDictionary()
)


def _trip_lock(trip_id: str) -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    locks = _trip_locks_by_loop.get(loop)
    if locks is None:
        locks = defaultdict(asyncio.Lock)
        _trip_locks_by_loop[loop] = locks
    return locks[trip_id]


# Phase 8 §4.5/EC-I-07: lets `DELETE /me` find the background task actually
# running a trip's generation (if any) and wait for it to notice
# cancellation at its next state boundary, rather than racing a cascade
# delete against an in-flight checkpoint write. Same per-loop-keyed pattern
# as `_trip_locks_by_loop` above, for the same reason (pytest-asyncio gives
# every test its own loop).
_running_tasks_by_loop: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Task]]" = (
    weakref.WeakKeyDictionary()
)


def register_running_task(trip_id: str, task: "asyncio.Task[Blackboard]") -> None:
    loop = asyncio.get_running_loop()
    tasks = _running_tasks_by_loop.setdefault(loop, {})
    tasks[trip_id] = task

    def _cleanup(_t: "asyncio.Task[Blackboard]") -> None:
        if tasks.get(trip_id) is task:
            tasks.pop(trip_id, None)

    task.add_done_callback(_cleanup)


def get_running_task(trip_id: str) -> "asyncio.Task[Blackboard] | None":
    loop = asyncio.get_running_loop()
    return _running_tasks_by_loop.get(loop, {}).get(trip_id)


async def _is_cancelled(session_factory: SessionFactory, trip_id: str) -> bool:
    async with session_factory() as session:
        trip = await session.get(Trip, trip_id)
        return trip is not None and trip.cancelled_at is not None

# Phase 5 §4.8: `None` in production (VerifyHandler opens a real client);
# tests pass one backed by `httpx.MockTransport` so link verification never
# touches a real socket.
HttpClientFactory = Callable[[], httpx.AsyncClient]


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
        # EC-I-07: `DELETE /me` (or the guest equivalent) sets `cancelled_at`
        # on the Trip row rather than deleting it out from under an
        # in-flight run -- checked at every state boundary so cancellation
        # never races a mid-state checkpoint write, only ever lands between
        # states (state_history shows exactly where).
        if await _is_cancelled(session_factory, bb.trip_id):
            bb.record_transition("CANCELLED")
            await save_checkpoint(session_factory, bb)
            await ctx.bus.publish(
                bb.trip_id,
                ErrorEvent(code="CANCELLED", message="This trip was deleted.", recoverable=False),
            )
            return bb

        current_state = bb.state
        handler = STATE_TABLE.get(current_state)
        if handler is None:
            bb.error = {"state": current_state, "reason": "no_handler", "note": f"no handler for {current_state}"}
            bb.record_transition("FAILED")
            await save_checkpoint(session_factory, bb)
            # Without a terminal event the client's SSE stream would
            # heartbeat forever with no way to learn the trip died.
            await ctx.bus.publish(
                bb.trip_id,
                ErrorEvent(code="FAILED", message=f"no handler for {current_state}", recoverable=False),
            )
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
            if plan_version == 1:
                # §12 "plan_generated" -- the FIRST time this trip reaches
                # DONE only; later DONE re-entries are revisions, already
                # counted via "regeneration_requested" at the request side
                # (double-counting either would inflate acceptance-rate math).
                from app.metrics import record_event

                await record_event(session_factory, "plan_generated", trip_id=bb.trip_id)
        elif bb.state == "FAILED":
            note = (bb.error or {}).get("note") or "Plan generation failed."
            await ctx.bus.publish(bb.trip_id, ErrorEvent(code="FAILED", message=note, recoverable=False))

    return bb


def _make_context(
    session_factory: SessionFactory,
    bus: EventBus | None,
    gateway: LLMGateway | None,
    http_client_factory: HttpClientFactory | None = None,
) -> EngineContext:
    from app.llm import get_default_gateway

    bus = bus or get_default_bus()
    gateway = gateway or get_default_gateway()

    async def checkpoint(bb: Blackboard) -> None:
        await save_checkpoint(session_factory, bb)

    return EngineContext(
        bus=bus, gateway=gateway, checkpoint=checkpoint, session_factory=session_factory,
        http_client_factory=http_client_factory,
    )


def _default_session_factory() -> SessionFactory:
    from app.db.session import async_session_maker

    return async_session_maker


async def start_trip(
    trip_id: str,
    first_message: str,
    *,
    guest_id: str | None = None,
    owner_id: str | None = None,
    bus: EventBus | None = None,
    gateway: LLMGateway | None = None,
    session_factory: SessionFactory | None = None,
    http_client_factory: HttpClientFactory | None = None,
) -> Blackboard:
    """Phase 8 §4.3: `guest_id`/`owner_id` stamp the Trip row at creation so
    ownership (guest-adoption on login, or a direct account trip) is known
    from the first checkpoint, not bolted on after."""
    session_factory = session_factory or _default_session_factory()
    # EC-F-06/EC-F-08: same per-trip lock as resume()/submit_message() -- a
    # revision arriving the instant a trip starts must still serialize behind
    # this run rather than racing it for the checkpoint row. The initial
    # checkpoint write happens INSIDE the lock too, or a concurrent
    # submit_message could observe (and clobber) a half-initialized row.
    async with _trip_lock(trip_id):
        async with session_factory() as session:
            if await session.get(Trip, trip_id) is None:
                session.add(Trip(id=trip_id, guest_id=guest_id, owner_id=owner_id))
                await session.commit()
        bb = Blackboard(trip_id=trip_id, conversation=[ConversationTurn(role="user", content=first_message)])
        ctx = _make_context(session_factory, bus, gateway, http_client_factory)
        await save_checkpoint(session_factory, bb)
        return await run_until_wait(bb, ctx, session_factory)


async def resume(
    trip_id: str,
    *,
    bus: EventBus | None = None,
    gateway: LLMGateway | None = None,
    session_factory: SessionFactory | None = None,
    http_client_factory: HttpClientFactory | None = None,
) -> Blackboard:
    session_factory = session_factory or _default_session_factory()
    async with _trip_lock(trip_id):
        bb = await load_checkpoint(session_factory, trip_id)
        if bb is None:
            raise ValueError(f"no checkpoint for trip {trip_id}")
        ctx = _make_context(session_factory, bus, gateway, http_client_factory)
        await revalidate_on_resume(bb, ctx.bus)
        return await run_until_wait(bb, ctx, session_factory)


async def submit_message(
    trip_id: str,
    message: str,
    *,
    idempotency_key: str | None = None,
    bus: EventBus | None = None,
    gateway: LLMGateway | None = None,
    session_factory: SessionFactory | None = None,
    http_client_factory: HttpClientFactory | None = None,
) -> Blackboard:
    """EC-F-08: a message arriving while this trip's generation is already
    running (any entrypoint -- start_trip/resume/submit_message) serializes
    behind it via the per-trip lock, instead of racing it for the checkpoint
    row. EC-I-10: a duplicate delivery carrying an `idempotency_key` already
    seen for this trip is a no-op -- returns the current state without
    re-running anything or spending tokens again."""
    session_factory = session_factory or _default_session_factory()
    async with _trip_lock(trip_id):
        bb = await load_checkpoint(session_factory, trip_id)
        if bb is None:
            raise ValueError(f"no checkpoint for trip {trip_id}")

        if idempotency_key is not None and idempotency_key in bb.processed_message_keys:
            return bb

        ctx = _make_context(session_factory, bus, gateway, http_client_factory)
        await revalidate_on_resume(bb, ctx.bus)

        bb.conversation.append(ConversationTurn(role="user", content=message))
        if idempotency_key is not None:
            bb.processed_message_keys[idempotency_key] = bb.state

        if bb.state == "CLARIFY" and bb.pending_questions is not None:
            bb.pending_questions = None
        elif bb.state == "DONE" and bb.draft_plan is not None:
            # Phase 5 §4.9: the revision loop -- narrow intents are fully
            # resolved inside handle_revision (bb.state stays DONE, a
            # precise plan_delta is published); wide intents transition bb
            # to the correct upstream state for run_until_wait, below, to
            # pick up exactly like a fresh run would.
            # §12 "regeneration_requested" fires HERE, not inside
            # handle_revision -- the wide-intent path there is unit-tested
            # to never open a DB session of its own (test_p5_revision_reentry
            # .py), since it only mutates `bb` and lets run_until_wait's own
            # checkpoint do the persisting.
            from app.metrics import record_event

            await record_event(session_factory, "regeneration_requested", trip_id=bb.trip_id)
            await handle_revision(bb, ctx, message)
        elif bb.state in TERMINAL_STATES:
            # A message to a FAILED trip (or DONE with no plan) rebuilds the
            # sections -- clearing per-run derived state first, or
            # SECTION_BUILD would skip every already-"completed" domain.
            bb.reset_for_reentry()
            bb.record_transition("SECTION_BUILD")

        return await run_until_wait(bb, ctx, session_factory)

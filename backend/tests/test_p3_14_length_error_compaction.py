"""EV-P3-13 / EC-F-14: the token estimator is a heuristic and can undercount;
the provider then truncates for length. The gateway should catch this
(app/llm/adapters/*.py raise LLMLengthError when finish_reason=="length") and
retry once with a compacted request; a second length failure falls through to
this state's ordinary failure policy (never an unbounded retry loop).
"""

import uuid

import pytest

from app.db.models import Trip
from app.llm.adapters.base import AdapterResult
from app.llm.budgeter import TokenBudgeter
from app.llm.client import LLMGateway
from app.llm.config import LIMITS
from app.llm.counter_store import InMemoryCounterStore
from app.llm.fixtures import FixtureStore
from app.llm.stub_schemas import StubEchoResult
from app.llm.types import LLMLengthError, ModelTier
from app.orchestrator.blackboard import Blackboard
from app.orchestrator.bus import EventBus
from app.orchestrator.engine import run_state
from app.orchestrator.states import EngineContext, StateResult


class LengthLimitedAdapter:
    """Raises LLMLengthError for the first `fail_count` calls (simulating the
    provider truncating for length -- finish_reason == "length"), then
    succeeds once the (simulated) compacted request fits."""

    def __init__(self, fail_count: int) -> None:
        self.fail_count = fail_count
        self.calls = 0
        self.max_tokens_seen: list[int] = []

    async def complete(self, *, system, user, model, max_tokens) -> AdapterResult:
        self.calls += 1
        self.max_tokens_seen.append(max_tokens)
        if self.calls <= self.fail_count:
            raise LLMLengthError("provider truncated for length")
        return AdapterResult(text='{"note": "fit after compaction", "ok": true}', prompt_tokens=10, completion_tokens=5)


def _make_gateway(adapter, tmp_path) -> LLMGateway:
    return LLMGateway(
        mode="record",
        adapter_factories={ModelTier.GROQ_70B: lambda: adapter},
        budgeters={ModelTier.GROQ_70B: TokenBudgeter("groq-70b", LIMITS[ModelTier.GROQ_70B], InMemoryCounterStore())},
        fixture_store=FixtureStore(tmp_path),
        log_call=None,
    )


class OneCallHandler:
    name = "SECTION_BUILD"

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        result = await ctx.gateway.call(
            agent="itinerary",
            prompt_id="stub",
            payload={"state": bb.state},
            output_schema=StubEchoResult,
            tier=ModelTier.GROQ_70B,
            max_output_tokens=200,
            trip_id=bb.trip_id,
        )
        return StateResult(next_state=result.data.note)


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-14")
async def test_p3_14_one_length_failure_triggers_compaction_retry_and_succeeds(tmp_path):
    adapter = LengthLimitedAdapter(fail_count=1)
    gw = _make_gateway(adapter, tmp_path)

    result = await gw.call(
        agent="itinerary",
        prompt_id="stub",
        payload={"state": "SECTION_BUILD"},
        output_schema=StubEchoResult,
        tier=ModelTier.GROQ_70B,
        max_output_tokens=200,
    )

    assert result.data.note == "fit after compaction"
    assert result.compacted is True
    assert adapter.calls == 2
    # Compaction requests fewer output tokens on the retry.
    assert adapter.max_tokens_seen[1] < adapter.max_tokens_seen[0]


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-14")
async def test_p3_14_second_length_failure_falls_through_to_state_failure_policy(
    tmp_path, async_session_maker
):
    adapter = LengthLimitedAdapter(fail_count=2)  # fails the original call AND the compaction retry
    gw = _make_gateway(adapter, tmp_path)
    bus = EventBus(async_session_maker)

    trip_id = f"length-error-{uuid.uuid4().hex[:8]}"
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()
    bb = Blackboard(trip_id=trip_id, state="SECTION_BUILD")

    async def _noop_checkpoint(_bb: Blackboard) -> None:
        return None

    ctx = EngineContext(bus=bus, gateway=gw, checkpoint=_noop_checkpoint)
    result = await run_state("SECTION_BUILD", OneCallHandler(), bb, ctx)

    # SECTION_BUILD's policy degrades to COMPOSE (same degrade_to as provider-down).
    assert result.next_state == "COMPOSE"
    assert adapter.calls == 2  # never a third, unbounded attempt

    history = await bus.history_since(trip_id, 0)
    error_events = [payload for _eid, payload in history if payload["type"] == "error"]
    assert len(error_events) == 1
    assert error_events[0]["code"] == "LENGTH_ERROR"
    assert bb.error["reason"] == "length_error"

"""EV-P3-04 / EC-F-01: Groq 429 mid-run. The budgeter should absorb most of
these, but if the provider still errors: backoff x3 with jitter, an
`agent_status` "still thinking" event on each retry, then the state's own
failure policy -- never an unhandled exception, never an infinite retry loop.
"""

import time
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
from app.llm.types import LLMProviderError, ModelTier
from app.orchestrator.blackboard import Blackboard
from app.orchestrator.bus import EventBus
from app.orchestrator.engine import run_state
from app.orchestrator.policies import policy_for
from app.orchestrator.states import EngineContext, StateResult


class FlakyAdapter:
    """Raises LLMProviderError for the first `fail_count` calls, then succeeds."""

    def __init__(self, fail_count: int) -> None:
        self.fail_count = fail_count
        self.calls = 0

    async def complete(self, *, system, user, model, max_tokens) -> AdapterResult:
        self.calls += 1
        if self.calls <= self.fail_count:
            raise LLMProviderError(f"simulated 429 (attempt {self.calls})")
        return AdapterResult(text='{"note": "recovered after retries", "ok": true}', prompt_tokens=10, completion_tokens=5)


def _make_gateway(adapter, tmp_path) -> LLMGateway:
    return LLMGateway(
        mode="record",
        adapter_factories={ModelTier.GROQ_70B: lambda: adapter},
        budgeters={ModelTier.GROQ_70B: TokenBudgeter("groq-70b", LIMITS[ModelTier.GROQ_70B], InMemoryCounterStore())},
        fixture_store=FixtureStore(tmp_path),
        log_call=None,
    )


class FlakyHandler:
    """Minimal state handler: makes exactly one gateway call so we can script
    the underlying adapter's failure pattern precisely."""

    name = "PROFILE_FREEZE"  # a state under DEFAULT_POLICY (on_provider_down="fail")

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        result = await ctx.gateway.call(
            agent="profile_freeze",
            prompt_id="stub",
            payload={"state": bb.state},
            output_schema=StubEchoResult,
            tier=ModelTier.GROQ_70B,
            max_output_tokens=100,
            trip_id=bb.trip_id,
        )
        return StateResult(next_state=result.data.note)


async def _run_flaky(fail_count: int, tmp_path, async_session_maker) -> tuple[Blackboard, list[dict], FlakyAdapter]:
    adapter = FlakyAdapter(fail_count)
    gw = _make_gateway(adapter, tmp_path)
    bus = EventBus(async_session_maker)

    trip_id = f"flaky-{uuid.uuid4().hex[:8]}"
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()
    bb = Blackboard(trip_id=trip_id)

    async def _noop_checkpoint(_bb: Blackboard) -> None:
        return None

    ctx = EngineContext(bus=bus, gateway=gw, checkpoint=_noop_checkpoint)
    result = await run_state("PROFILE_FREEZE", FlakyHandler(), bb, ctx)

    history = await bus.history_since(trip_id, 0)
    events = [payload for _eid, payload in history]
    return bb, events, adapter, result


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-01")
async def test_p3_07_two_429s_then_success_with_backoff_and_still_thinking(tmp_path, async_session_maker):
    t0 = time.monotonic()
    bb, events, adapter, result = await _run_flaky(2, tmp_path, async_session_maker)
    elapsed = time.monotonic() - t0

    assert adapter.calls == 3  # 2 failures + 1 success
    assert result.next_state == "recovered after retries"

    still_thinking = [e for e in events if e["type"] == "agent_status" and "still thinking" in e["message"]]
    assert len(still_thinking) == 2  # one per retry

    # backoff_base_s=1.0 for PROFILE_FREEZE (DEFAULT_POLICY): attempt 1 waits
    # ~1s, attempt 2 waits ~2s (before jitter) -- so this must take a while,
    # not return instantly (proves it actually backed off, not busy-looped).
    assert elapsed >= 1.0 + 2.0 - 0.5  # tolerate jitter/scheduling slack on the low end

    # Never a user-visible stack trace: no error event at all for a run that
    # ultimately succeeded.
    assert not any(e["type"] == "error" for e in events)


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-01")
@pytest.mark.inv("INV-3")
async def test_p3_07_five_429s_exhausts_retries_and_fires_state_failure_policy(tmp_path, async_session_maker):
    policy = policy_for("PROFILE_FREEZE")
    assert policy.max_retries == 3  # DEFAULT_POLICY -- pin the assumption this test relies on

    bb, events, adapter, result = await _run_flaky(5, tmp_path, async_session_maker)

    # 1 initial attempt + 3 retries = 4 total; never an unbounded retry loop.
    assert adapter.calls == 4
    # PROFILE_FREEZE has no custom policy (DEFAULT_POLICY: on_provider_down="fail").
    assert result.next_state == "FAILED"

    error_events = [e for e in events if e["type"] == "error" and e["code"] == "PROVIDER_DOWN"]
    assert len(error_events) == 1
    assert error_events[0]["recoverable"] is False
    # INV-3: the failure is a visible, structured event -- never a bare exception.
    assert "simulated 429" in error_events[0]["message"]

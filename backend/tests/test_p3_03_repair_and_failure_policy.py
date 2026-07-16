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
from app.llm.types import LLMSchemaError, ModelTier
from app.orchestrator.blackboard import Blackboard
from app.orchestrator.bus import EventBus
from app.orchestrator.engine import run_state
from app.orchestrator.states import EngineContext, StateResult


class ScriptedAdapter:
    """Returns each text in `texts` in order, one per call."""

    def __init__(self, texts: list[str]) -> None:
        self.texts = list(texts)
        self.calls = 0

    async def complete(self, *, system, user, model, max_tokens) -> AdapterResult:
        self.calls += 1
        text = self.texts[min(self.calls - 1, len(self.texts) - 1)]
        return AdapterResult(text=text, prompt_tokens=10, completion_tokens=5)


def _make_gateway(adapter, tmp_path) -> LLMGateway:
    return LLMGateway(
        mode="record",
        adapter_factories={ModelTier.GROQ_70B: lambda: adapter},
        budgeters={ModelTier.GROQ_70B: TokenBudgeter("groq-70b", LIMITS[ModelTier.GROQ_70B], InMemoryCounterStore())},
        fixture_store=FixtureStore(tmp_path),
        log_call=None,
    )


@pytest.mark.phase3
@pytest.mark.inv("INV-1")
@pytest.mark.asyncio
async def test_p3_03_invalid_once_then_repaired(tmp_path):
    adapter = ScriptedAdapter(["not json at all", '{"note": "recovered", "ok": true}'])
    gw = _make_gateway(adapter, tmp_path)

    result = await gw.call(
        agent="intake",
        prompt_id="stub",
        payload={"state": "INTAKE"},
        output_schema=StubEchoResult,
        tier=ModelTier.GROQ_70B,
        max_output_tokens=100,
    )

    assert result.repaired is True
    assert result.data.note == "recovered"
    assert adapter.calls == 2


@pytest.mark.phase3
@pytest.mark.inv("INV-1")
@pytest.mark.asyncio
async def test_p3_03_invalid_twice_raises_schema_error(tmp_path):
    adapter = ScriptedAdapter(["still not json", "nope, again not json"])
    gw = _make_gateway(adapter, tmp_path)

    with pytest.raises(LLMSchemaError):
        await gw.call(
            agent="intake",
            prompt_id="stub",
            payload={"state": "INTAKE"},
            output_schema=StubEchoResult,
            tier=ModelTier.GROQ_70B,
            max_output_tokens=100,
        )
    assert adapter.calls == 2


@pytest.mark.phase3
@pytest.mark.inv("INV-3")
@pytest.mark.asyncio
async def test_p3_03_schema_error_triggers_degrade_and_visible_error_event(tmp_path, async_session_maker):
    """A state whose failure policy degrades on schema error must: (a) move to
    the configured degrade_to state, not FAILED, and (b) publish a visible
    ErrorEvent that a client would see over SSE."""
    adapter = ScriptedAdapter(["broken", "still broken"])
    gw = _make_gateway(adapter, tmp_path)
    bus = EventBus(async_session_maker)

    class AlwaysBrokenHandler:
        name = "CRITIC_LOOP"

        async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
            await ctx.gateway.call(
                agent="critic",
                prompt_id="stub",
                payload={"state": "CRITIC_LOOP"},
                output_schema=StubEchoResult,
                tier=ModelTier.GROQ_70B,
                max_output_tokens=100,
                trip_id=bb.trip_id,
            )
            raise AssertionError("unreachable: gateway.call should have raised LLMSchemaError")

    trip_id = f"policy-test-{uuid.uuid4().hex[:8]}"
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()
    bb = Blackboard(trip_id=trip_id)

    async def _noop_checkpoint(_bb: Blackboard) -> None:
        return None

    ctx = EngineContext(bus=bus, gateway=gw, checkpoint=_noop_checkpoint)
    result = await run_state("CRITIC_LOOP", AlwaysBrokenHandler(), bb, ctx)

    # CRITIC_LOOP's policy degrades to VERIFY on schema error, per app/orchestrator/policies.py
    assert result.next_state == "VERIFY"

    history = await bus.history_since(trip_id, 0)
    error_events = [payload for _eid, payload in history if payload["type"] == "error"]
    assert len(error_events) == 1
    assert error_events[0]["code"] == "SCHEMA_ERROR"
    assert error_events[0]["recoverable"] is True

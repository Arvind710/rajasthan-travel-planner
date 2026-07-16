"""EV-P3-05 / EC-F-02: Groq hard outage (all retries exhausted).

Pre-PROFILE_FREEZE (INTAKE): a friendly, recoverable notice; the trip is
*saved in INTAKE*, not killed -- resumable once the provider recovers.

Post-freeze (ROUTE_SEARCH/SECTION_BUILD/BUDGET_RECONCILE): degrade forward to
COMPOSE so the trip still finishes deterministically with whatever did
complete; CRITIC_LOOP/VERIFY skips are already labelled unreviewed/unverified.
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
from app.llm.types import LLMProviderError, ModelTier
from app.orchestrator.blackboard import Blackboard
from app.orchestrator.bus import EventBus
from app.orchestrator.engine import run_state
from app.orchestrator.states import EngineContext, StateResult


class AlwaysDownAdapter:
    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, *, system, user, model, max_tokens) -> AdapterResult:
        self.calls += 1
        raise LLMProviderError("provider is down")


def _make_gateway(adapter, tmp_path) -> LLMGateway:
    return LLMGateway(
        mode="record",
        adapter_factories={ModelTier.GROQ_70B: lambda: adapter},
        budgeters={ModelTier.GROQ_70B: TokenBudgeter("groq-70b", LIMITS[ModelTier.GROQ_70B], InMemoryCounterStore())},
        fixture_store=FixtureStore(tmp_path),
        log_call=None,
    )


class OneCallHandler:
    def __init__(self, name: str, agent: str) -> None:
        self.name = name
        self._agent = agent

    async def run(self, bb: Blackboard, ctx: EngineContext) -> StateResult:
        await ctx.gateway.call(
            agent=self._agent,
            prompt_id="stub",
            payload={"state": bb.state},
            output_schema=StubEchoResult,
            tier=ModelTier.GROQ_70B,
            max_output_tokens=100,
            trip_id=bb.trip_id,
        )
        raise AssertionError("unreachable: provider is always down in this test")


async def _run(state_name: str, agent: str, async_session_maker, tmp_path):
    adapter = AlwaysDownAdapter()
    gw = _make_gateway(adapter, tmp_path)
    bus = EventBus(async_session_maker)
    trip_id = f"provider-down-{uuid.uuid4().hex[:8]}"
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()
    bb = Blackboard(trip_id=trip_id, state=state_name)

    checkpoints: list[str] = []

    async def _checkpoint(b: Blackboard) -> None:
        checkpoints.append(b.state)

    ctx = EngineContext(bus=bus, gateway=gw, checkpoint=_checkpoint)
    result = await run_state(state_name, OneCallHandler(state_name, agent), bb, ctx)
    history = await bus.history_since(trip_id, 0)
    events = [payload for _eid, payload in history]
    return bb, result, events, adapter


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-02")
@pytest.mark.inv("INV-3")
async def test_p3_08_pre_freeze_outage_pauses_with_friendly_notice_trip_saved_in_intake(
    async_session_maker, tmp_path
):
    bb, result, events, adapter = await _run("INTAKE", "intake", async_session_maker, tmp_path)

    # "Trip saved in INTAKE": a pause, never a hard FAILED -- the state is
    # left exactly where it was so resume() just tries again.
    assert result.next_state is None
    assert result.wait is True

    notices = [e for e in events if e["type"] == "notice" and e["code"] == "PROVIDER_DOWN"]
    assert len(notices) == 1
    # "friendly" -- no raw exception text, no stack trace leaked to the client.
    assert "provider is down" not in notices[0]["message"]
    assert "try again" in notices[0]["message"].lower() or "saved" in notices[0]["message"].lower()

    assert not any(e["type"] == "error" for e in events)  # no scary terminal error either


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-02")
@pytest.mark.inv("INV-3")
@pytest.mark.parametrize("state_name,agent", [
    ("ROUTE_SEARCH", "route_search"),
    ("SECTION_BUILD", "itinerary"),
    ("BUDGET_RECONCILE", "budget_reconcile"),
])
async def test_p3_08_post_freeze_outage_degrades_to_compose_deterministically(
    state_name, agent, async_session_maker, tmp_path
):
    bb, result, events, adapter = await _run(state_name, agent, async_session_maker, tmp_path)

    # Post-freeze: never a hard stop -- always degrades forward to COMPOSE so
    # the trip still finishes with whatever did complete.
    assert result.next_state == "COMPOSE"

    error_events = [e for e in events if e["type"] == "error" and e["code"] == "PROVIDER_DOWN"]
    assert len(error_events) == 1
    assert error_events[0]["recoverable"] is True  # INV-3: visible, non-silent degrade
    assert bb.error["reason"] == "provider_down"
    assert bb.error["note"] == "degraded"


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-02")
async def test_p3_08_critic_and_verify_outage_labels_unreviewed_and_unverified(async_session_maker, tmp_path):
    critic_bb, critic_result, _events, _adapter = await _run("CRITIC_LOOP", "critic", async_session_maker, tmp_path)
    assert critic_result.next_state == "VERIFY"
    assert critic_bb.error["note"] == "unreviewed"

    verify_bb, verify_result, _events2, _adapter2 = await _run("VERIFY", "verify", async_session_maker, tmp_path)
    assert verify_result.next_state == "COMPOSE"
    assert verify_bb.error["note"] == "unverified"

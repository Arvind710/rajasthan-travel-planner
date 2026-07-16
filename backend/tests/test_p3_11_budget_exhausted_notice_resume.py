"""EV-P3-02 / EC-F-04: daily Groq token budget exhausts mid-plan.

Correct behavior: checkpoint at the state boundary; an SSE `notice` (not
`error`) with an honest ETA; no partial-garbage plan; the trip resumes
automatically (i.e. a plain `resume()` call succeeds) once the clock crosses
the provider's reset boundary -- never a hard FAILED, never silent data loss.
"""

import uuid

import pytest

from app.db.models import Trip
from app.llm.budgeter import TokenBudgeter
from app.llm.clock import FakeClock
from app.llm.config import ProviderLimits
from app.llm.counter_store import InMemoryCounterStore
from app.llm.types import BudgetExhausted
from app.orchestrator.blackboard import Blackboard
from app.orchestrator.bus import EventBus
from app.orchestrator.engine import run_state
from app.orchestrator.states import EngineContext, StateResult


class BudgetExhaustedHandler:
    name = "SECTION_BUILD"

    def __init__(self, budgeter: TokenBudgeter) -> None:
        self._budgeter = budgeter

    async def run(self, bb, ctx) -> StateResult:
        await self._budgeter.acquire(10)  # will raise once the daily cap is hit
        return StateResult(next_state="BUDGET_RECONCILE")


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-04")
@pytest.mark.inv("INV-3")
@pytest.mark.inv("INV-5")
async def test_p3_11_budget_exhausted_pauses_with_eta_and_resumes_after_reset(async_session_maker):
    clock = FakeClock(start=0.0)
    store = InMemoryCounterStore()
    limits = ProviderLimits(rpm=1000, tpm=1_000_000, rpd=3, tpd=1_000_000)
    budgeter = TokenBudgeter("groq-budget-pause", limits, store, clock)

    for _ in range(3):
        await budgeter.acquire(10)  # exhaust today's request cap

    trip_id = f"budget-pause-{uuid.uuid4().hex[:8]}"
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()

    bb = Blackboard(trip_id=trip_id, state="SECTION_BUILD")
    bus = EventBus(async_session_maker)
    checkpoints: list[str] = []

    async def _checkpoint(b: Blackboard) -> None:
        checkpoints.append(b.state)

    ctx = EngineContext(bus=bus, gateway=None, checkpoint=_checkpoint)
    result = await run_state("SECTION_BUILD", BudgetExhaustedHandler(budgeter), bb, ctx)

    # Pause in place -- state boundary checkpoint, not a hard FAILED.
    assert result.wait is True
    assert result.next_state is None

    history = await bus.history_since(trip_id, 0)
    notices = [payload for _eid, payload in history if payload["type"] == "notice"]
    assert len(notices) == 1
    assert notices[0]["code"] == "BUDGET_EXHAUSTED"
    assert notices[0]["resume_at"] is not None
    assert "2026-01-02T00:00:00" in notices[0]["resume_at"]  # next UTC midnight from FakeClock's start_date

    # Never a scary terminal error for a transient, universal condition.
    assert not any(payload["type"] == "error" for _eid, payload in history)
    assert bb.error["reason"] == "budget_exhausted"

    # No partial-garbage plan: draft_plan untouched by the pause.
    assert bb.draft_plan is None

    # Once the clock crosses the reset boundary, the same call succeeds --
    # this is what "resumes automatically" cashes out to: whatever re-invokes
    # the state (a scheduler poll, the next client action) just works.
    clock.advance_day(1)
    resumed_result = await run_state("SECTION_BUILD", BudgetExhaustedHandler(budgeter), bb, ctx)
    assert resumed_result.next_state == "BUDGET_RECONCILE"


@pytest.mark.phase3
@pytest.mark.ec("EC-F-04")
def test_p3_11_budget_exhausted_carries_reset_at():
    exc = BudgetExhausted("daily cap hit")
    assert exc.reset_at is None  # optional -- callers that don't pass one still work

    from datetime import datetime, timezone

    reset = datetime(2026, 3, 1, tzinfo=timezone.utc)
    exc2 = BudgetExhausted("daily cap hit", reset_at=reset)
    assert exc2.reset_at == reset

"""One SECTION_BUILD domain's LLM failure must not abort the whole build.

Live 2026-07-21: the food agent's LLMLengthError escaped the domain loop,
run_state degraded the entire state to COMPOSE, and stays/transport/
experiences never ran while BUDGET_RECONCILE/CRITIC_LOOP/VERIFY were skipped
outright -- an un-critiqued plan with no stays, no logistics and no ledger
behind a clean DONE.
"""

import uuid

import pytest

from app.agents import profile as profile_agent
from app.db.models import Trip
from app.llm.types import LLMLengthError
from app.orchestrator.blackboard import Blackboard
from app.orchestrator.bus import EventBus
from app.orchestrator.states import (
    SECTION_BUILD_DOMAINS,
    EngineContext,
    SectionBuildHandler,
)
from evals.golden_trips.personas import GOLDEN_PERSONAS


def _make_bb(trip_id: str) -> Blackboard:
    # No route -> every domain builder returns early without an LLM call, so
    # these tests exercise exactly the loop's isolation logic and nothing else.
    bb = Blackboard(trip_id=trip_id, profile=GOLDEN_PERSONAS["domestic_weekender"])
    profile_agent.freeze(bb)
    bb.state = "SECTION_BUILD"
    return bb


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.inv("INV-3")
async def test_one_domain_failure_skips_only_that_section(async_session_maker, monkeypatch):
    """food blows up -> experiences still runs, state completes to
    BUDGET_RECONCILE, and the degrade is visible (quality flag + notice)."""

    async def _boom(self, bb, ctx):
        raise LLMLengthError("simulated: length-exceeded twice even after compaction")

    monkeypatch.setattr(SectionBuildHandler, "_build_food", _boom)

    bus = EventBus(async_session_maker)
    trip_id = f"section-iso-{uuid.uuid4().hex[:8]}"
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()

    bb = _make_bb(trip_id)

    async def _checkpoint(b: Blackboard) -> None:
        pass

    ctx = EngineContext(bus=bus, gateway=None, checkpoint=_checkpoint, session_factory=async_session_maker)
    result = await SectionBuildHandler().run(bb, ctx)

    # The state completes and moves FORWARD -- not a degrade-jump to COMPOSE.
    assert result.next_state == "BUDGET_RECONCILE"
    # Every domain is marked progressed, including the failed one (so a
    # resume never re-runs it in a loop).
    assert set(bb.section_build_progress) == set(SECTION_BUILD_DOMAINS)
    # The degrade is visible, never silent (INV-3).
    assert "section_food_degraded" in bb.quality_flags
    history = await bus.history_since(trip_id, 0)
    notices = [p for _eid, p in history if p["type"] == "notice" and p["code"] == "SECTION_DEGRADED"]
    assert len(notices) == 1
    assert "food" in notices[0]["message"]


@pytest.mark.phase5
@pytest.mark.asyncio
async def test_budget_exhausted_still_pauses_not_skips(async_session_maker, monkeypatch):
    """BudgetExhausted keeps its designed pause-until-reset semantics
    (EC-F-15): it must propagate out of the domain loop, NOT be swallowed
    as a skipped section."""
    from app.llm.types import BudgetExhausted

    async def _exhausted(self, bb, ctx):
        raise BudgetExhausted("groq-70b daily budget exhausted")

    monkeypatch.setattr(SectionBuildHandler, "_build_food", _exhausted)

    bus = EventBus(async_session_maker)
    trip_id = f"section-iso-{uuid.uuid4().hex[:8]}"
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()
    bb = _make_bb(trip_id)

    async def _checkpoint(b: Blackboard) -> None:
        pass

    ctx = EngineContext(bus=bus, gateway=None, checkpoint=_checkpoint, session_factory=async_session_maker)
    with pytest.raises(BudgetExhausted):
        await SectionBuildHandler().run(bb, ctx)
    assert "food" not in bb.section_build_progress  # resume retries it after reset

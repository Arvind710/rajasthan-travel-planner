"""Regression tests for wide-revision re-entry (Phase 5 §4.9).

Bug this guards against: nothing reset `bb.section_build_progress` (or the
other per-run derived fields) when a DONE trip re-entered the pipeline for a
wide revision, so SECTION_BUILD skipped every "already completed" domain and
the "rebuilt" plan silently kept all its stale sections; accumulator fields
(booking_checklist) would double up on any domain that did re-run.
"""

from dataclasses import dataclass
from typing import Any

import pytest

from app.agents import composer
from app.agents.schemas import RevisionClassifyResult
from app.orchestrator.blackboard import SECTION_BUILD_DOMAINS, Blackboard
from app.orchestrator.revise import handle_revision
from app.orchestrator.states import EngineContext


@dataclass
class _StubResult:
    data: RevisionClassifyResult
    prompt_tokens: int = 10
    completion_tokens: int = 10


class _StubGateway:
    def __init__(self, intent: str, target_day: int | None = None, target_city: str | None = None) -> None:
        self._intent = intent
        self._target_day = target_day
        self._target_city = target_city

    async def call(self, **_kwargs: Any) -> _StubResult:
        return _StubResult(
            data=RevisionClassifyResult(
                intent=self._intent, target_day=self._target_day, target_city=self._target_city, notes=""
            )
        )


class _StubBus:
    async def publish(self, *_args: Any, **_kwargs: Any) -> int:
        return 0


def _done_blackboard() -> Blackboard:
    bb = Blackboard(trip_id="reentry-test", state="DONE")
    bb.hard_constraints = {"travel_dates": "10 November 2026", "trip_duration": 3}
    bb.route = {
        "city_sequence": ["Jaipur"],
        "nights_per_city": {"Jaipur": 3},
        "why": "test",
        "rejected": [],
        "city_id_by_name": {"Jaipur": "jaipur"},
    }
    # Simulate a completed run's derived state.
    bb.section_build_progress = list(SECTION_BUILD_DOMAINS)
    bb.candidates = {"itinerary": [], "stays": [], "transport": [], "food": [], "experiences": []}
    bb.booking_checklist = [{"task": "Book trains", "book_by": "2026-10-01", "kb_id": None}]
    bb.ledger = {"total_estimated": 100.0}
    bb.quality_flags = ["stale flag"]
    bb.critic_round = 2
    bb.error = {"state": "CRITIC_LOOP", "reason": "spend_cap", "note": "unreviewed"}
    bb.draft_plan = composer.assemble(bb)
    return bb


def _ctx(gateway: _StubGateway) -> EngineContext:
    async def _checkpoint(_bb: Blackboard) -> None:
        return None

    def _session_factory() -> Any:  # wide paths return before using the session
        raise AssertionError("wide revision path must not open a DB session")

    return EngineContext(bus=_StubBus(), gateway=gateway, checkpoint=_checkpoint, session_factory=_session_factory)


@pytest.mark.phase5
@pytest.mark.asyncio
async def test_wide_revision_resets_per_run_state_and_reenters_route_search() -> None:
    bb = _done_blackboard()
    await handle_revision(bb, _ctx(_StubGateway("add_city")), "add Jodhpur to the trip")

    assert bb.state == "ROUTE_SEARCH"
    # Without the reset, SECTION_BUILD would skip every domain and keep
    # every stale section/accumulator below.
    assert bb.section_build_progress == []
    assert bb.candidates == {}
    assert bb.booking_checklist == []
    assert bb.ledger is None
    assert bb.quality_flags == []
    assert bb.critic_round == 0
    assert bb.error is None
    # The contract and the version-bump base survive the reset.
    assert bb.hard_constraints["trip_duration"] == 3
    assert bb.draft_plan is not None


@pytest.mark.phase5
@pytest.mark.asyncio
async def test_date_shift_revision_applies_the_new_dates() -> None:
    bb = _done_blackboard()
    await handle_revision(bb, _ctx(_StubGateway("date_shift")), "shift the trip to 5 February 2027 instead")

    assert bb.state == "ROUTE_SEARCH"
    # The re-entered pipeline reads dates from hard_constraints -- without
    # this, ROUTE_SEARCH re-ran with the OLD dates and changed nothing.
    assert "february" in str(bb.hard_constraints["travel_dates"]).lower()


@pytest.mark.phase5
@pytest.mark.asyncio
async def test_unknown_intent_falls_back_to_section_rebuild_with_reset() -> None:
    bb = _done_blackboard()
    await handle_revision(bb, _ctx(_StubGateway("unknown")), "hmm can you just make it better")

    assert bb.state == "SECTION_BUILD"
    assert bb.section_build_progress == []
    assert bb.candidates == {}

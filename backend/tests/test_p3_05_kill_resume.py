import uuid
from pathlib import Path

import pytest

from app.llm.client import LLMGateway
from app.llm.fixtures import FixtureStore
from app.orchestrator import engine
from app.orchestrator.blackboard import SECTION_BUILD_DOMAINS
from app.orchestrator.bus import EventBus
from app.orchestrator.persistence import load_checkpoint, save_checkpoint

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "llm"
FIRST_MESSAGE = "Plan me a 5-day romantic trip to Udaipur and Jodhpur, mid-range budget."
CLARIFY_ANSWER = "We have dates: 10-15 Dec."


def _replay_gateway() -> LLMGateway:
    return LLMGateway(
        mode="replay",
        adapter_factories={},
        budgeters={},
        fixture_store=FixtureStore(FIXTURES_DIR),
        log_call=None,
    )


@pytest.mark.phase3
@pytest.mark.ec("EC-F-07")
@pytest.mark.inv("INV-4")
@pytest.mark.asyncio
async def test_p3_05_resume_continues_from_checkpoint_without_rerunning_states(async_session_maker):
    trip_id = f"kill-resume-{uuid.uuid4().hex[:8]}"
    bus = EventBus(async_session_maker)
    gw = _replay_gateway()

    bb = await engine.start_trip(trip_id, FIRST_MESSAGE, bus=bus, gateway=gw, session_factory=async_session_maker)
    bb = await engine.submit_message(trip_id, CLARIFY_ANSWER, bus=bus, gateway=gw, session_factory=async_session_maker)
    # Phase 4: a legitimate 2nd CLARIFY round (capped by the engine either
    # way) is closed out with "you decide" so the scenario reaches DONE.
    while bb.state == "CLARIFY":
        bb = await engine.submit_message(trip_id, "You decide", bus=bus, gateway=gw, session_factory=async_session_maker)
    assert bb.state == "DONE"
    full_run_history = list(bb.state_history)

    # Simulate a crash mid-SECTION_BUILD: roll a checkpoint back to right after
    # two of the five domains were built, as if the process died there.
    killed = bb.model_copy(deep=True)
    killed.state = "SECTION_BUILD"
    killed.state_history = full_run_history[: full_run_history.index("SECTION_BUILD")]
    # Named explicitly (not sliced by position) so this test doesn't silently
    # break if SECTION_BUILD_DOMAINS' order changes -- Phase 5 prepended
    # "local_intel" ahead of "itinerary".
    pre_done_domains = ("local_intel", "itinerary", "food")
    killed.section_build_progress = list(pre_done_domains)
    # Real domains hold real (possibly empty, for this empty-KB scenario
    # where routing found zero candidate cities) content, not a generic
    # stub-note string -- "food" gets an obviously-fake placeholder here to
    # prove resume does NOT rebuild an already-done domain. ("food" is used
    # rather than "stays"/"transport" because Composer pydantic-validates
    # those two lists at COMPOSE time -- a fake string there would fail
    # validation instead of proving the point; "food" rides along inside
    # itinerary day dicts and Composer never re-validates it directly.)
    killed.candidates = {"local_intel": [], "itinerary": [], "food": ["pre-crash-food"]}
    killed.draft_plan = None
    killed.ledger = None
    killed.critic_findings = []
    killed.critic_round = 0
    killed.verification = None
    await save_checkpoint(async_session_maker, killed)

    resumed = await engine.resume(trip_id, bus=bus, gateway=gw, session_factory=async_session_maker)

    assert resumed.state == "DONE"
    # The pre-crash domains were NOT rebuilt (their placeholder content survives)...
    assert resumed.candidates["itinerary"] == []
    assert resumed.candidates["food"] == ["pre-crash-food"]
    # ...while every domain not in pre_done_domains was completed on resume.
    for domain in SECTION_BUILD_DOMAINS:
        if domain in pre_done_domains:
            continue
        assert domain in resumed.candidates

    # SECTION_BUILD appears exactly once in history -- resume did not restart
    # already-completed top-level states from scratch.
    assert resumed.state_history.count("SECTION_BUILD") == 1
    assert resumed.state_history == full_run_history

    # And the checkpoint on disk reflects the resumed run, not the killed one.
    reloaded = await load_checkpoint(async_session_maker, trip_id)
    assert reloaded is not None
    assert reloaded.state == "DONE"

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
    killed.section_build_progress = list(SECTION_BUILD_DOMAINS[:2])
    # Phase 4: "itinerary" now holds real narrated Day dicts (or an empty
    # list, for this empty-KB scenario where routing found zero candidate
    # cities), not a generic stub-note string like the other domains.
    killed.candidates = {"itinerary": [], "stays": ["pre-crash-stays"]}
    killed.draft_plan = None
    killed.ledger = None
    killed.critic_findings = []
    killed.critic_round = 0
    killed.verification = None
    await save_checkpoint(async_session_maker, killed)

    resumed = await engine.resume(trip_id, bus=bus, gateway=gw, session_factory=async_session_maker)

    assert resumed.state == "DONE"
    # The two pre-crash domains were NOT rebuilt (their placeholder content survives)...
    assert resumed.candidates["itinerary"] == []
    assert resumed.candidates["stays"] == ["pre-crash-stays"]
    # ...while the remaining three domains were completed on resume.
    for domain in SECTION_BUILD_DOMAINS[2:]:
        assert domain in resumed.candidates

    # SECTION_BUILD appears exactly once in history -- resume did not restart
    # already-completed top-level states from scratch.
    assert resumed.state_history.count("SECTION_BUILD") == 1
    assert resumed.state_history == full_run_history

    # And the checkpoint on disk reflects the resumed run, not the killed one.
    reloaded = await load_checkpoint(async_session_maker, trip_id)
    assert reloaded is not None
    assert reloaded.state == "DONE"

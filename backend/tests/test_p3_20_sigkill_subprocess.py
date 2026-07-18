"""EV-P3-09 / EC-F-07: SIGKILL a real worker process mid-SECTION_BUILD (not a
hand-edited Blackboard -- see test_p3_05_kill_resume.py for that faster,
narrower variant) and prove `resume()` completes cleanly afterward:
`state_history` shows SECTION_BUILD exactly once, and side effects from the
domains that had already been checkpointed before the kill are not redone.
"""

import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app.orchestrator import engine
from app.orchestrator.blackboard import SECTION_BUILD_DOMAINS
from app.orchestrator.persistence import load_checkpoint

BACKEND_DIR = Path(__file__).resolve().parent.parent
CLARIFY_ANSWER = "We have dates: 10-15 Dec."


def _spawn_demo(env: dict) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-u", "scripts/demo_run.py"],
        cwd=BACKEND_DIR,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-07")
@pytest.mark.inv("INV-4")
async def test_p3_20_sigkill_worker_mid_section_build_then_resume_completes(async_session_maker):
    env = dict(os.environ)
    env["LLM_MODE"] = "replay"
    env["DATABASE_URL"] = os.environ["DATABASE_URL"]

    proc = _spawn_demo(env)
    trip_id: str | None = None
    section_ready_count = 0
    deadline = time.monotonic() + 30

    try:
        while time.monotonic() < deadline:
            line = proc.stdout.readline()
            if not line:
                if proc.poll() is not None:
                    break
                continue
            if trip_id is None:
                m = re.match(r"^trip_id: (\S+)$", line)
                if m:
                    trip_id = m.group(1)
            if "section_ready" in line:
                section_ready_count += 1
                if section_ready_count >= 3:
                    # Kill it now -- mid-SECTION_BUILD. (The checkpoint after
                    # each domain is a separate DB commit from the SSE publish
                    # that produced this printed line, so exactly how many of
                    # the N printed lines are durably checkpointed by the time
                    # SIGKILL lands is inherently racy -- we only need "some
                    # progress, but not all 5 domains" to have survived.)
                    os.kill(proc.pid, signal.SIGKILL)
                    break
        proc.wait(timeout=10)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)

    assert trip_id is not None, "never saw a trip_id printed before the deadline"
    assert section_ready_count >= 3
    assert proc.returncode != 0  # SIGKILL, not a clean exit

    # The checkpoint reflects the kill: mid-SECTION_BUILD, with some (but not
    # all 5) domains durably persisted.
    killed_checkpoint = await load_checkpoint(async_session_maker, trip_id)
    assert killed_checkpoint is not None
    assert killed_checkpoint.state == "SECTION_BUILD"
    done_before_kill = list(killed_checkpoint.section_build_progress)
    assert 1 <= len(done_before_kill) < len(SECTION_BUILD_DOMAINS)

    # resume() in-process picks up exactly where the killed worker left off.
    # bus=/gateway= explicit: both get_default_*() fallbacks route DB work
    # through an app-global engine whose pool is shared across per-test
    # event loops (see test_p5_gate_extras.py for the failure mode).
    from app.llm.client import LLMGateway
    from app.llm.fixtures import FixtureStore
    from app.orchestrator.bus import EventBus

    replay_gw = LLMGateway(
        mode="replay",
        adapter_factories={},
        budgeters={},
        fixture_store=FixtureStore(Path(__file__).resolve().parent / "fixtures" / "llm"),
        log_call=None,
    )
    resumed = await engine.resume(
        trip_id, session_factory=async_session_maker, bus=EventBus(async_session_maker), gateway=replay_gw
    )

    assert resumed.state == "DONE"
    assert resumed.state_history.count("SECTION_BUILD") == 1  # no duplicate re-entry
    for domain in SECTION_BUILD_DOMAINS:
        assert domain in resumed.candidates
        # Phase 4/5: every domain now runs a real agent, not a generic stub
        # note -- this subprocess runs against the empty travel_planner_test
        # DB (no candidate cities), so zero content per domain is the
        # correct, non-duplicated result, not just "== 1" like the old stubs.
        assert len(resumed.candidates[domain]) <= 1  # not rebuilt/duplicated
    # The domains that were already done before the kill weren't redone --
    # their pre-kill placeholder content is exactly what survives.
    for domain in done_before_kill:
        assert resumed.candidates[domain] == killed_checkpoint.candidates[domain]

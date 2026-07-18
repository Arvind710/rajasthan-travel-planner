import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parent.parent


@pytest.mark.phase3
def test_p3_04_demo_run_streams_events_in_order(async_session_maker):
    env = dict(os.environ)
    env["LLM_MODE"] = "replay"
    env["DATABASE_URL"] = os.environ["DATABASE_URL"]

    proc = subprocess.run(
        [sys.executable, "scripts/demo_run.py"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, f"demo_run.py failed:\nstdout={proc.stdout}\nstderr={proc.stderr}"

    trip_match = re.search(r"^trip_id: (\S+)$", proc.stdout, re.MULTILINE)
    assert trip_match, proc.stdout

    event_lines = [line for line in proc.stdout.splitlines() if re.match(r"^\[\s*\d+\]\s+\S+", line)]
    assert len(event_lines) >= 8, f"expected >= 8 SSE events, got {len(event_lines)}:\n{proc.stdout}"

    kinds = [re.match(r"^\[\s*\d+\]\s+(\S+)", line).group(1) for line in event_lines]
    assert "question" in kinds, "demo run must include a CLARIFY question wait"
    assert kinds.index("question") < len(kinds) - 1, "there must be events after the question (the resume)"
    assert kinds[-1] == "done"
    assert "=== done:" in proc.stdout
    assert "final state=DONE" in proc.stdout


@pytest.mark.phase3
@pytest.mark.asyncio
async def test_p3_04_demo_run_llm_calls_are_logged(async_session_maker):
    """Re-runs the demo (each run gets a fresh random trip_id) and checks that
    every gateway call it made is logged in llm_calls with token counts and a
    prompt version.

    NOTE: async on purpose. The old sync version ran the DB fetch via
    `asyncio.run(...)` -- a throwaway event loop -- against the fixture's
    engine, whose pool lives on the session-scoped loop. The connection
    opened inside the throwaway loop went back into the pool bound to a
    CLOSED loop, and whichever later test's engine teardown touched it blew
    up with "Event loop is closed" (the suite's long-standing deep-run
    flake, see PROGRESS.md)."""
    env = dict(os.environ)
    env["LLM_MODE"] = "replay"

    proc = subprocess.run(
        [sys.executable, "scripts/demo_run.py"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    trip_id = re.search(r"^trip_id: (\S+)$", proc.stdout, re.MULTILINE).group(1)

    async with async_session_maker() as session:
        result = await session.execute(
            text(
                "SELECT agent_name, prompt_id, prompt_version, prompt_tokens, completion_tokens, fixture_hit "
                "FROM llm_calls WHERE trip_id = :trip_id ORDER BY id"
            ),
            {"trip_id": trip_id},
        )
        rows = result.all()

    # Phase 5: route_search/itinerary/stays/transport/food/experiences/
    # budget/critic all correctly skip their LLM call entirely when there's
    # no real content to justify one (this test's DB has no seeded cities/
    # attractions by the time it runs, and Verification is pure code with no
    # LLM step at all) -- a real behavior improvement over the old Phase 3/4
    # stubs, which always fired exactly one call regardless of content. So
    # the floor here can only assume what always fires unconditionally:
    # intent+clarify (>=1 round each) and compose's polish call.
    assert len(rows) >= 5, f"expected >= 5 llm_calls rows, got {len(rows)}"
    real_prompt_ids = {"extract", "phrase", "justify", "narrate", "section"}
    seen_prompt_ids = {prompt_id for _a, prompt_id, *_ in rows}
    assert seen_prompt_ids & real_prompt_ids, f"expected at least one real Phase 4 prompt_id, got {seen_prompt_ids}"
    for _agent_name, prompt_id, prompt_version, prompt_tokens, completion_tokens, fixture_hit in rows:
        assert prompt_id in real_prompt_ids | {"stub"}
        assert prompt_version == 1
        assert prompt_tokens is not None and prompt_tokens > 0
        assert completion_tokens is not None and completion_tokens > 0
        assert fixture_hit is True

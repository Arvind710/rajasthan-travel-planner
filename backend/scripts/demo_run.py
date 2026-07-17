"""Phase 4 acceptance demo: drives the orchestrator state machine INTAKE->DONE
end-to-end using the real Intent/Clarification/Profile/Routing/Itinerary/
Composer agents (stays/transport/food/experiences/budget_reconcile/critic/
verify are still Phase 3 stubs -- their real agents land in Phase 5),
printing the SSE event stream as it happens.

Defaults to LLM_MODE=replay so it runs with zero network calls against the
fixtures committed in tests/fixtures/llm/. Use scripts/record_fixtures.py
(never LLM_MODE=record here directly) to regenerate those fixtures.
"""

import argparse
import asyncio
import json
import os
import sys
import uuid
from pathlib import Path

os.environ.setdefault("LLM_MODE", "replay")

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_ROOT_DIR = _BACKEND_DIR.parent
sys.path.insert(0, str(_BACKEND_DIR))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(_ROOT_DIR / ".env")
os.environ.setdefault("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/planner")

from app.db.session import async_session_maker  # noqa: E402
from app.orchestrator import engine, get_default_bus  # noqa: E402
from app.orchestrator.persistence import load_checkpoint  # noqa: E402

# Fixed scenario text -- must match what tests/fixtures/llm/ was recorded
# against (shared with tests/test_p3_01/05/18/20 and test_p3_04's replay
# fixtures). Only "honeymoon" is wired up: it's this fixed romantic/mid-range
# scenario, chosen to double as the Phase 3 regression tests' shared fixture
# set rather than a genuine multi-persona selector -- see evals/golden_trips/
# (3 real personas, run through the pipeline directly, not via this script)
# for actual persona coverage.
PERSONAS = {
    "honeymoon": "Plan me a 5-day romantic trip to Udaipur and Jodhpur, mid-range budget.",
}
FIRST_MESSAGE = PERSONAS["honeymoon"]
# Phase 4: the real Clarification Agent may ask up to 2 rounds (§4.2); the
# first answers dates explicitly, any further round is closed out with the
# "you decide" escape hatch so the demo always reaches DONE deterministically.
CLARIFY_ANSWERS = ["We have dates: 10-15 Dec.", "You decide", "You decide"]


def _print_event(event_id: int, payload: dict) -> None:
    kind = payload["type"]
    if kind == "agent_status":
        print(f"[{event_id:>3}] agent_status  {payload['agent']:<16} {payload['message']}")
    elif kind == "question":
        qs = ", ".join(q["text"] for q in payload["questions"])
        print(f"[{event_id:>3}] question      round {payload['round']}: {qs}")
    elif kind == "section_ready":
        print(f"[{event_id:>3}] section_ready {payload['path']:<16} {payload['content']}")
    elif kind == "plan_delta":
        print(f"[{event_id:>3}] plan_delta    ({len(payload['json_patch'])} patch op(s))")
    elif kind == "done":
        print(f"[{event_id:>3}] done          plan_version={payload['plan_version']}")
    elif kind == "error":
        print(f"[{event_id:>3}] error         {payload['code']}: {payload['message']} (recoverable={payload['recoverable']})")
    else:
        print(f"[{event_id:>3}] {kind}  {json.dumps(payload)}")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--persona", choices=sorted(PERSONAS), default="honeymoon")
    args = parser.parse_args()
    first_message = PERSONAS[args.persona]

    trip_id = f"demo-{uuid.uuid4().hex[:8]}"
    print(f"=== Phase 4 demo run (LLM_MODE={os.environ['LLM_MODE']}, persona={args.persona}) ===")
    print(f"trip_id: {trip_id}")
    print(f"message: {first_message!r}\n")

    bus = get_default_bus()
    event_count = 0
    answers_used = 0

    stream = bus.stream(trip_id, last_event_id=0)
    driver_task = asyncio.create_task(engine.start_trip(trip_id, first_message))

    stream_iter = stream.__aiter__()
    while True:
        # A driver crash (e.g. FixtureMissing) before it publishes any event
        # would otherwise hang here forever -- the SSE stream just keeps
        # heartbeating with no terminal event ever coming. Race the next
        # stream item against the driver task so a crash surfaces immediately.
        next_item = asyncio.ensure_future(stream_iter.__anext__())
        done, _pending = await asyncio.wait({next_item, driver_task}, return_when=asyncio.FIRST_COMPLETED)

        if driver_task in done and next_item not in done:
            exc = driver_task.exception()
            if exc is not None:
                next_item.cancel()
                print(f"\n!!! driver task crashed: {exc!r}")
                raise exc

        try:
            event_id, payload = await next_item
        except StopAsyncIteration:
            break

        if payload is None:
            continue  # heartbeat
        event_count += 1
        _print_event(event_id, payload)

        if payload["type"] == "question" and answers_used < len(CLARIFY_ANSWERS):
            await driver_task  # CLARIFY is a wait-state; the driver has already suspended.
            answer = CLARIFY_ANSWERS[answers_used]
            answers_used += 1
            print(f"\n>>> auto-answering clarify round {payload['round']}: {answer!r}\n")
            driver_task = asyncio.create_task(engine.submit_message(trip_id, answer))

    await driver_task

    bb = await load_checkpoint(async_session_maker, trip_id)
    print(f"\n=== done: {event_count} SSE events, final state={bb.state} ===")
    if bb.draft_plan is not None:
        print(f"plan_version={bb.draft_plan.plan_version}")
        print(f"trip_theme={bb.draft_plan.at_a_glance.trip_theme!r}")
        print(f"city_sequence={bb.draft_plan.at_a_glance.city_sequence}")
    print(f"state_history={bb.state_history}")


if __name__ == "__main__":
    asyncio.run(main())

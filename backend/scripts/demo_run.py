"""Phase 3 acceptance demo: drives the orchestrator state machine INTAKE->DONE
end-to-end using stub agents, printing the SSE event stream as it happens.

Defaults to LLM_MODE=replay so it runs with zero network calls against the
fixtures committed in tests/fixtures/llm/. Run with LLM_MODE=record (and real
GROQ_API_KEY/OPENAI_API_KEY) to regenerate those fixtures from live calls.
"""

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

# Fixed scenario text -- must match what tests/fixtures/llm/ was recorded against.
FIRST_MESSAGE = "Plan me a 5-day romantic trip to Udaipur and Jodhpur, mid-range budget."
CLARIFY_ANSWER = "We have dates: 10-15 Dec."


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
    trip_id = f"demo-{uuid.uuid4().hex[:8]}"
    print(f"=== Phase 3 demo run (LLM_MODE={os.environ['LLM_MODE']}) ===")
    print(f"trip_id: {trip_id}")
    print(f"message: {FIRST_MESSAGE!r}\n")

    bus = get_default_bus()
    event_count = 0
    answered = False

    stream = bus.stream(trip_id, last_event_id=0)
    driver_task = asyncio.create_task(engine.start_trip(trip_id, FIRST_MESSAGE))

    async for event_id, payload in stream:
        if payload is None:
            continue  # heartbeat
        event_count += 1
        _print_event(event_id, payload)

        if payload["type"] == "question" and not answered:
            answered = True
            await driver_task  # CLARIFY is a wait-state; start_trip has already suspended.
            print(f"\n>>> auto-answering clarify round {payload['round']}: {CLARIFY_ANSWER!r}\n")
            driver_task = asyncio.create_task(engine.submit_message(trip_id, CLARIFY_ANSWER))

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

"""Same technique as capture_golden_payloads.py, for the demo/regression
scenario (scripts/demo_run.py's FIRST_MESSAGE/CLARIFY_ANSWERS, shared with
tests/test_p3_01/05/18/20's fixture-replay tests). See that file's docstring
for when to prefer this over scripts/record_fixtures.py.

Usage:
    python scripts/capture_demo_payloads.py dev    # real dev `planner` DB (scripts/demo_run.py's own scenario)
    python scripts/capture_demo_payloads.py empty  # empty travel_planner_test DB (Phase 3 regression tests)
    python scripts/capture_demo_payloads.py <target> intake,clarify   # replay already-authored fixtures for
                                                                       # these agents for real, capture only
                                                                       # what's left (do this second, after
                                                                       # authoring intake+clarify, so
                                                                       # route_search/itinerary/compose see
                                                                       # the real upstream content)
"""

import asyncio
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("LLM_MODE", "replay")

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_ROOT_DIR = _BACKEND_DIR.parent
sys.path.insert(0, str(_BACKEND_DIR))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(_ROOT_DIR / ".env")

DEV_DATABASE_URL = "postgresql+asyncpg://postgres:postgres@localhost:5432/planner"
TEST_DATABASE_URL = "postgresql+asyncpg://postgres:postgres@localhost:5432/travel_planner_test"

FIRST_MESSAGE = "Plan me a 5-day romantic trip to Udaipur and Jodhpur, mid-range budget."
CLARIFY_ANSWERS = ["We have dates: 10-15 Dec.", "You decide", "You decide"]

CAPTURED: list[dict] = []


class CapturingGateway:
    def __init__(self, replay_agents: set[str] | None = None) -> None:
        self.replay_agents = replay_agents or set()

    async def call(self, *, agent, prompt_id, payload, output_schema, tier, max_output_tokens, trip_id=None):
        from app.llm.fixtures import FixtureStore, fixture_key
        from app.llm.prompts import load
        from app.llm.types import LLMResult

        template = load(agent, prompt_id)
        key = fixture_key(prompt_id, template.version, payload, tier.value)

        if agent in self.replay_agents:
            store = FixtureStore(_BACKEND_DIR / "tests" / "fixtures" / "llm")
            record = store.load(agent, key)
            if record is not None:
                data = output_schema.model_validate(record["response"])
                return LLMResult(
                    data=data, model=record["model"], tier=tier,
                    prompt_tokens=record["prompt_tokens"], completion_tokens=record["completion_tokens"], latency_ms=0,
                )

        CAPTURED.append(
            {"agent": agent, "prompt_id": prompt_id, "version": template.version, "tier": tier.value, "key": key, "payload": payload}
        )
        placeholder = _placeholder_for(agent, output_schema, payload)
        return LLMResult(data=placeholder, model="placeholder", tier=tier, prompt_tokens=1, completion_tokens=1, latency_ms=0)


def _placeholder_for(agent, output_schema, payload):
    from app.agents.schemas import (
        ComposerPolishResult,
        DayNarration,
        ItineraryNarrateResult,
        RoutingJustifyResult,
    )
    from app.llm.stub_schemas import StubEchoResult
    from app.models.traveller import TravellerProfile

    if output_schema is TravellerProfile:
        return TravellerProfile()  # all-unknown -- a legitimate, valid placeholder
    if output_schema is RoutingJustifyResult:
        return RoutingJustifyResult(chosen_candidate_id=payload["candidates"][0]["candidate_id"], why="placeholder", rejected=[])
    if output_schema is ItineraryNarrateResult:
        return ItineraryNarrateResult(
            days=[DayNarration(day_number=d["day_number"], theme="placeholder", rationale="placeholder", activity_rationales={}) for d in payload["days"]]
        )
    if output_schema is ComposerPolishResult:
        return ComposerPolishResult(trip_theme="placeholder", best_single_decision="placeholder", reasoning_intro="placeholder")
    if output_schema.__name__ == "ClarifyPhraseResult":
        from app.agents.schemas import ClarifyPhraseResult, PhrasedQuestion

        return ClarifyPhraseResult(
            questions=[PhrasedQuestion(slot_path=s["slot_path"], text=f"placeholder question about {s['slot_path']}?", quick_options=["A", "B"]) for s in payload["slots"]]
        )
    return StubEchoResult(note="placeholder", ok=True)


async def _drive(trip_id: str, gw) -> None:
    from app.orchestrator import engine

    bb = await engine.start_trip(trip_id, FIRST_MESSAGE, gateway=gw)
    print(f"  after start_trip: state={bb.state}")
    i = 0
    while bb.state == "CLARIFY" and i < len(CLARIFY_ANSWERS):
        bb = await engine.submit_message(trip_id, CLARIFY_ANSWERS[i], gateway=gw)
        print(f"  after answer {i + 1}: state={bb.state}")
        i += 1
    print(f"  final state={bb.state}")


async def main() -> None:
    target = sys.argv[1] if len(sys.argv) > 1 else "empty"
    replay_agents = set(sys.argv[2].split(",")) if len(sys.argv) > 2 else set()
    db_url = DEV_DATABASE_URL if target == "dev" else TEST_DATABASE_URL
    os.environ["DATABASE_URL"] = db_url

    if target == "empty":
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import create_async_engine

        eng = create_async_engine(db_url)
        async with eng.begin() as conn:
            tables = (
                await conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename != 'alembic_version'"))
            ).scalars().all()
            if tables:
                await conn.execute(text(f"TRUNCATE TABLE {', '.join(tables)} RESTART IDENTITY CASCADE"))
        await eng.dispose()

    gw = CapturingGateway(replay_agents=replay_agents)
    import uuid

    trip_id = f"capture-{target}-{uuid.uuid4().hex[:8]}"
    await _drive(trip_id, gw)

    out_path = f"/tmp/demo_payloads_{target}.json"
    with open(out_path, "w") as f:
        json.dump(CAPTURED, f, indent=2, default=str)
    print(f"\ncaptured {len(CAPTURED)} payloads -> {out_path}")


asyncio.run(main())

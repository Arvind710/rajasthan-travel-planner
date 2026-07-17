"""Phase 4 §7 guardrail: the ONLY sanctioned way to record real LLM fixtures.
Never record from inside a test; never with live keys inside a test run.

Drives three deterministic scenarios once each against live Groq/OpenAI
(LLM_MODE=record), committing the resulting fixtures under
tests/fixtures/llm/. Re-run only when a prompt's content changes (bump its
.vN.md version first) or a new call site is added.

Usage (from backend/, with real GROQ_API_KEY/OPENAI_API_KEY in .env):
    .venv/bin/python3 scripts/record_fixtures.py --target demo         # real dev `planner` DB -- scripts/demo_run.py's own scenario
    .venv/bin/python3 scripts/record_fixtures.py --target regression   # same scenario, empty DB -- Phase 3's fixture-replay regression tests
    .venv/bin/python3 scripts/record_fixtures.py --target golden       # synthetic golden-trip KB -- the 3 evals/golden_trips/ personas
    .venv/bin/python3 scripts/record_fixtures.py --target all          # all of the above
"""

import argparse
import asyncio
import os
import sys
import uuid
from pathlib import Path

os.environ["LLM_MODE"] = "record"

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_ROOT_DIR = _BACKEND_DIR.parent
sys.path.insert(0, str(_BACKEND_DIR))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(_ROOT_DIR / ".env")

DEV_DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/planner")
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/travel_planner_test"
)

FIRST_MESSAGE = "Plan me a 5-day romantic trip to Udaipur and Jodhpur, mid-range budget."
CLARIFY_ANSWER = "We have dates: 10-15 Dec."


def _to_asyncpg_url(url: str) -> str:
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


async def _drive_conversation(engine_mod, trip_id: str, session_factory, bus) -> None:
    """Runs the demo scenario: FIRST_MESSAGE, then CLARIFY_ANSWER, then
    "You decide" for as many further rounds as the real Clarification Agent
    asks (bounded by the engine's own CLARIFY_MAX_ROUNDS=2)."""
    bb = await engine_mod.start_trip(trip_id, FIRST_MESSAGE, bus=bus, session_factory=session_factory)
    print(f"  after start_trip: state={bb.state}")
    answers = [CLARIFY_ANSWER, "You decide", "You decide"]
    i = 0
    while bb.state == "CLARIFY" and i < len(answers):
        bb = await engine_mod.submit_message(trip_id, answers[i], bus=bus, session_factory=session_factory)
        print(f"  after answer {i + 1} ({answers[i]!r}): state={bb.state}")
        i += 1
    print(f"  final state={bb.state}, gate_incidents={len(bb.gate_incidents)}")


async def record_demo(target_db_url: str, label: str) -> None:
    os.environ["DATABASE_URL"] = target_db_url
    from app.db.session import async_session_maker  # noqa: PLC0415
    from app.orchestrator import engine, get_default_bus  # noqa: PLC0415

    print(f"=== recording [{label}] against {target_db_url.split('@')[-1]} ===")
    trip_id = f"record-{label}-{uuid.uuid4().hex[:8]}"
    bus = get_default_bus()
    await _drive_conversation(engine, trip_id, async_session_maker, bus)


async def _truncate_all(session_factory) -> None:
    from sqlalchemy import text  # noqa: PLC0415

    async with session_factory() as session:
        tables = (
            await session.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename != 'alembic_version'")
            )
        ).scalars().all()
        if tables:
            await session.execute(text(f"TRUNCATE TABLE {', '.join(tables)} RESTART IDENTITY CASCADE"))
            await session.commit()


async def record_regression() -> None:
    os.environ["DATABASE_URL"] = TEST_DATABASE_URL
    from app.db.session import async_session_maker  # noqa: PLC0415
    from app.orchestrator import engine, get_default_bus  # noqa: PLC0415

    print(f"=== recording [regression] against empty {TEST_DATABASE_URL.split('@')[-1]} ===")
    await _truncate_all(async_session_maker)
    trip_id = f"record-regression-{uuid.uuid4().hex[:8]}"
    bus = get_default_bus()
    await _drive_conversation(engine, trip_id, async_session_maker, bus)


async def record_golden() -> None:
    os.environ["DATABASE_URL"] = TEST_DATABASE_URL
    from app.db.models import Trip  # noqa: PLC0415
    from app.db.session import async_session_maker  # noqa: PLC0415
    from app.orchestrator import get_default_bus  # noqa: PLC0415
    from app.orchestrator.blackboard import Blackboard  # noqa: PLC0415
    from app.orchestrator.engine import _make_context, run_until_wait  # noqa: PLC0415
    from evals.golden_trips.kb_fixture import seed_golden_kb  # noqa: PLC0415
    from evals.golden_trips.personas import GOLDEN_PERSONAS  # noqa: PLC0415

    print(f"=== recording [golden] against synthetic KB in {TEST_DATABASE_URL.split('@')[-1]} ===")
    await _truncate_all(async_session_maker)
    async with async_session_maker() as session:
        await seed_golden_kb(session)
        await session.commit()

    bus = get_default_bus()
    for name, profile in GOLDEN_PERSONAS.items():
        trip_id = f"golden-{name}"
        print(f"  --- persona {name} ---")
        async with async_session_maker() as session:
            session.add(Trip(id=trip_id))
            await session.commit()
        bb = Blackboard(trip_id=trip_id, profile=profile, state="PROFILE_FREEZE")
        ctx = _make_context(async_session_maker, bus, None)
        bb = await run_until_wait(bb, ctx, async_session_maker)
        print(f"  final state={bb.state}, gate_incidents={len(bb.gate_incidents)}")


async def _run_target(target: str) -> None:
    if target == "demo":
        await record_demo(_to_asyncpg_url(DEV_DATABASE_URL), "demo")
    elif target == "regression":
        await record_regression()
    elif target == "golden":
        await record_golden()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", choices=["demo", "regression", "golden", "all"], default="all")
    args = parser.parse_args()

    if args.target == "all":
        # Each target's DB URL feeds app.db.session's module-level engine,
        # created once at import time -- a single process can only ever bind
        # to one DB. Re-invoke this script once per target as a fresh
        # subprocess instead of trying to hot-swap the engine in-process.
        import subprocess

        for target in ("demo", "regression", "golden"):
            print(f"\n########## target={target} ##########")
            proc = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--target", target], cwd=_BACKEND_DIR)
            if proc.returncode != 0:
                raise SystemExit(f"recording target={target} failed (exit {proc.returncode})")
        print("\nAll targets recorded. Review `git status` under tests/fixtures/llm/ before committing.")
        return

    asyncio.run(_run_target(args.target))
    print("\nDone. Review `git status` under tests/fixtures/llm/ before committing.")


if __name__ == "__main__":
    main()

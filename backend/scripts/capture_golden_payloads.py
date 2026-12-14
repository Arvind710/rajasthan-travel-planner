"""Companion to author_golden_fixtures.py -- an alternative to
scripts/record_fixtures.py --target golden for the golden-trip fixture set
specifically. Prefer record_fixtures.py (real Groq/OpenAI calls) normally;
this pair exists because three real personas x multiple LLM call sites in
quick succession reliably burns through Groq's real per-minute rate limit
when re-recording repeatedly during development (each fresh process's
in-memory TokenBudgeter has no memory of another process's recent calls).

Runs the golden-trip pipeline with a capturing fake gateway (zero network
calls) to discover the EXACT payload + fixture key each LLM call site would
use for each persona, given the current deterministic code + golden KB.
Dumps them to /tmp/golden_payloads.json for author_golden_fixtures.py, which
writes real (hand-grounded, never-invented-fact) responses at those exact
keys. Usage:

    python scripts/capture_golden_payloads.py                       # capture everything fresh
    python scripts/capture_golden_payloads.py route_search,itinerary # replay already-authored
                                                                      # fixtures for these agents for
                                                                      # real, capture only what's left
                                                                      # (compose depends on itinerary's
                                                                      # actual narrated theme text, so
                                                                      # do this second pass after
                                                                      # authoring route_search+itinerary)
"""

import asyncio
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/travel_planner_test")
os.environ["LLM_MODE"] = "replay"  # irrelevant, our fake gateway never touches real mode logic

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

CAPTURED: list[dict] = []


class CapturingGateway:
    """For `replay_agents`, replays an already-authored fixture for real (so
    downstream payloads -- e.g. compose/section depending on itinerary's
    actual narrated themes -- reflect the real authored content, not a
    placeholder). Every other agent is captured with a placeholder response."""

    def __init__(self, replay_agents: set[str] | None = None) -> None:
        self.replay_agents = replay_agents or set()

    async def call(self, *, agent, prompt_id, payload, output_schema, tier, max_output_tokens, trip_id=None):
        from app.llm.fixtures import FixtureStore, fixture_key
        from app.llm.prompts import load
        from app.llm.types import LLMResult

        template = load(agent, prompt_id)
        key = fixture_key(prompt_id, template.version, payload, tier.value)

        if prompt_id == "rerank":
            # Golden fixtures never record the reranker: in replay it gets
            # FixtureMissing and keeps the deterministic order (rule #19).
            # Mirror that here instead of handing it a placeholder.
            from app.llm.types import FixtureMissing

            raise FixtureMissing(f"no fixture for {agent}/{key} (rerank is never recorded)")

        if agent in self.replay_agents:
            store = FixtureStore(Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "llm")
            record = store.load(agent, key)
            if record is not None:
                data = output_schema.model_validate(record["response"])
                return LLMResult(
                    data=data, model=record["model"], tier=tier,
                    prompt_tokens=record["prompt_tokens"], completion_tokens=record["completion_tokens"], latency_ms=0,
                )

        CAPTURED.append(
            {
                "agent": agent,
                "prompt_id": prompt_id,
                "version": template.version,
                "tier": tier.value,
                "key": key,
                "payload": payload,
                "trip_id": trip_id,
            }
        )
        placeholder = _placeholder_for(output_schema, payload)
        return LLMResult(
            data=placeholder, model="placeholder", tier=tier, prompt_tokens=1, completion_tokens=1, latency_ms=0
        )


def _placeholder_for(output_schema, payload):
    from app.agents.schemas import (
        BudgetPhraseResult,
        ComposerPolishResult,
        CriticReviewResult,
        DayNarration,
        FoodCurateResult,
        ItineraryNarrateResult,
        RoutingJustifyResult,
        StaysJustifyResult,
        TransportTradeoffsResult,
    )

    if output_schema is BudgetPhraseResult:
        return BudgetPhraseResult(summary="placeholder", levers=list(payload.get("levers", []))[:3])
    if output_schema is CriticReviewResult:
        return CriticReviewResult(findings=[])

    if output_schema is RoutingJustifyResult:
        return RoutingJustifyResult(chosen_candidate_id=payload["candidates"][0]["candidate_id"], why="placeholder", rejected=[])
    if output_schema is ItineraryNarrateResult:
        return ItineraryNarrateResult(
            days=[
                DayNarration(day_number=d["day_number"], theme="placeholder", rationale="placeholder", activity_rationales={})
                for d in payload["days"]
            ]
        )
    if output_schema is ComposerPolishResult:
        return ComposerPolishResult(trip_theme="placeholder", best_single_decision="placeholder", reasoning_intro="placeholder")
    if output_schema is StaysJustifyResult:
        from app.agents.schemas import CityStayJustification

        return StaysJustifyResult(
            cities=[
                CityStayJustification(city=c["city"], why_this_beat_runner_up="placeholder", room_type_advice="placeholder", neighbourhood_note="placeholder")
                for c in payload["cities"]
            ]
        )
    if output_schema is TransportTradeoffsResult:
        from app.agents.schemas import LegTradeoff

        return TransportTradeoffsResult(legs=[LegTradeoff(leg=leg["leg"], tradeoff_prose="placeholder") for leg in payload["legs"]])
    if output_schema is FoodCurateResult:
        from app.agents.schemas import RestaurantCuration

        return FoodCurateResult(
            restaurants=[RestaurantCuration(restaurant_id=r["id"], curation_note="placeholder", dish_descriptions={}) for r in payload["restaurants"]]
        )
    from app.llm.stub_schemas import StubEchoResult

    return StubEchoResult(note="placeholder", ok=True)


async def main():
    engine = create_async_engine(os.environ["DATABASE_URL"])
    async with engine.begin() as conn:
        tables = (
            await conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename != 'alembic_version'")
            )
        ).scalars().all()
        if tables:
            await conn.execute(text(f"TRUNCATE TABLE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    from app.db.models import Trip
    from app.orchestrator.blackboard import Blackboard
    from app.orchestrator.bus import EventBus
    from app.orchestrator.engine import _make_context, run_until_wait
    from app.orchestrator.persistence import save_checkpoint
    from evals.golden_trips.kb_fixture import seed_golden_kb
    from evals.golden_trips.personas import GOLDEN_PERSONAS

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
    from fixtures.mock_http import always_ok_client_factory

    async with Session() as session:
        await seed_golden_kb(session)
        await session.commit()

    bus = EventBus(Session)
    replay_agents = set(sys.argv[1].split(",")) if len(sys.argv) > 1 else set()
    gw = CapturingGateway(replay_agents=replay_agents)

    for name, profile in GOLDEN_PERSONAS.items():
        trip_id = f"golden-{name}"
        async with Session() as session:
            session.add(Trip(id=trip_id))
            await session.commit()
        bb = Blackboard(trip_id=trip_id, profile=profile, state="PROFILE_FREEZE")
        ctx = _make_context(Session, bus, gw, always_ok_client_factory())
        await save_checkpoint(Session, bb)
        bb = await run_until_wait(bb, ctx, Session)
        print(f"{name}: final state={bb.state}, days={len(bb.draft_plan.days) if bb.draft_plan else 'n/a'}")

    with open("/tmp/golden_payloads.json", "w") as f:
        json.dump(CAPTURED, f, indent=2, default=str)
    print(f"\ncaptured {len(CAPTURED)} LLM call payloads -> /tmp/golden_payloads.json")

    await engine.dispose()


asyncio.run(main())

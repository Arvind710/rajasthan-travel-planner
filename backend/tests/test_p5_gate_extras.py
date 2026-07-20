"""evals.md §P5 "Gate extras": EV-P5-X01 (zero-pending recursive sweep),
EV-P5-X02 (revision diff), EV-P5-X03 (backend sanitizer / EC-H-06 server
side), EV-P5-X04 (full-plan token audit).
"""


import pytest
from fixtures.mock_http import always_ok_client_factory

from app.llm.adapters.base import AdapterResult
from app.llm.budgeter import TokenBudgeter
from app.llm.client import LLMGateway
from app.llm.config import LIMITS
from app.llm.counter_store import InMemoryCounterStore
from app.llm.fixtures import FixtureStore
from app.llm.types import ModelTier
from app.orchestrator import engine
from evals.golden_trips.personas import GOLDEN_PERSONAS
from tests.test_p4_golden_trips import _replay_gateway, _run_persona


def _walk_strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _walk_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_strings(v)


# --- EV-P5-X01: zero-pending recursive sweep -------------------------------------


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.parametrize("persona_name", list(GOLDEN_PERSONAS.keys()))
async def test_p5_x01_zero_pending_nodes_recursively(golden_kb, async_session_maker, persona_name):
    bb = await _run_persona(persona_name, golden_kb, async_session_maker)
    dumped = bb.draft_plan.model_dump(mode="json")
    offenders = [s for s in _walk_strings(dumped) if "pending" in s.lower()]
    assert offenders == [], f"{persona_name}: found 'pending' text still in the plan: {offenders}"


# --- EV-P5-X02: revision diff -----------------------------------------------------


class _ScriptedAdapter:
    def __init__(self, texts: list[str]) -> None:
        self.texts = list(texts)
        self.calls = 0

    async def complete(self, *, system, user, model, max_tokens) -> AdapterResult:
        self.calls += 1
        text = self.texts[min(self.calls - 1, len(self.texts) - 1)]
        return AdapterResult(text=text, prompt_tokens=50, completion_tokens=30)


@pytest.mark.phase5
@pytest.mark.asyncio
async def test_p5_x02_make_day_4_lazier_only_touches_day_4(golden_kb, async_session_maker, tmp_path):
    bb = await _run_persona("international_couple", golden_kb, async_session_maker)
    assert bb.state == "DONE"
    assert len(bb.draft_plan.days) >= 4
    old_version = bb.draft_plan.plan_version
    day4_before = next(d for d in bb.draft_plan.days if d.day_number == 4)
    assert day4_before.activities  # something real to lighten

    classify_json = '{"intent": "adjust_pace", "target_day": 4, "target_city": null, "notes": "wants it lazier"}'
    narrate_json = (
        '{"days": [{"day_number": 4, "theme": "A slower Day 4", '
        '"rationale": "Day 4 now leaves real breathing room in the afternoon.", "activity_rationales": {}}]}'
    )
    groq_8b = _ScriptedAdapter([classify_json])
    groq_70b = _ScriptedAdapter([narrate_json])
    revise_gw = LLMGateway(
        mode="record",
        adapter_factories={ModelTier.GROQ_8B: lambda: groq_8b, ModelTier.GROQ_70B: lambda: groq_70b},
        budgeters={
            ModelTier.GROQ_8B: TokenBudgeter("groq-8b", LIMITS[ModelTier.GROQ_8B], InMemoryCounterStore()),
            ModelTier.GROQ_70B: TokenBudgeter("groq-70b", LIMITS[ModelTier.GROQ_70B], InMemoryCounterStore()),
        },
        fixture_store=FixtureStore(tmp_path),
        log_call=None,
    )

    # bus= must be explicit: omitting it falls back to get_default_bus(),
    # whose app-global engine pool may hold asyncpg connections created on
    # an EARLIER test's (now closed) event loop -- pytest-asyncio 1.x gives
    # every test its own loop, so reusing that pool at suite depth dies with
    # "Event loop is closed" (this suite's long-standing deep-run flake).
    from app.orchestrator.bus import EventBus

    bb_after = await engine.submit_message(
        bb.trip_id, "make day 4 lazier", gateway=revise_gw, session_factory=async_session_maker,
        bus=EventBus(async_session_maker),
        http_client_factory=always_ok_client_factory(),
    )

    assert bb_after.state == "DONE"
    assert bb_after.draft_plan.plan_version == old_version + 1  # plan_version incremented
    assert groq_8b.calls + groq_70b.calls <= 3  # <= 3 Groq calls consumed

    for day in bb_after.draft_plan.days:
        if day.day_number == 4:
            continue
        before = next(d for d in bb.draft_plan.days if d.day_number == day.day_number)
        assert day.model_dump(mode="json") == before.model_dump(mode="json"), f"day {day.day_number} changed unexpectedly"

    day4_after = next(d for d in bb_after.draft_plan.days if d.day_number == 4)
    assert day4_after.model_dump(mode="json") != day4_before.model_dump(mode="json")
    # One activity was freed up -- a real, not cosmetic-only, pace change.
    freed = [a for a in day4_after.activities if a.name == "Free time" and a.protected]
    assert freed

    # Regression: the narrow path never re-enters run_until_wait (state stays
    # DONE), so it must checkpoint for itself -- without that, the in-memory
    # `bb_after` above looks right while GET /plan, exports and any later
    # revision all reload the PRE-revision plan from the DB.
    from app.orchestrator.persistence import load_checkpoint

    bb_reloaded = await load_checkpoint(async_session_maker, bb.trip_id)
    assert bb_reloaded is not None
    assert bb_reloaded.draft_plan.plan_version == old_version + 1
    day4_reloaded = next(d for d in bb_reloaded.draft_plan.days if d.day_number == 4)
    assert day4_reloaded.model_dump(mode="json") == day4_after.model_dump(mode="json")


# --- EV-P5-X03: backend sanitizer (EC-H-06 server side) ---------------------------


@pytest.mark.phase5
@pytest.mark.asyncio
async def test_p5_x03_adversarial_entity_name_survives_as_inert_data(golden_kb):
    """This backend is a JSON API -- it never interpolates an entity name
    into raw HTML/templates/eval'd code anywhere in the agent pipeline, so a
    script-tag name is always inert DATA, never executable. Proven here by
    round-tripping a planted adversarial stay name through the real
    Accommodation Agent pipeline + JSON serialization; the client-side
    render-time escaping this data eventually needs is EV-P6-07's job (a
    Playwright no-script-execution assertion), not this backend's."""
    from datetime import datetime, timezone

    from app.db.models import Stay

    payload_name = "<script>alert(1)</script> Haveli"
    golden_kb.add(Stay(
        id="stay-adversarial", name=payload_name, slug="stay-adversarial", city_id="jaipur",
        tier="boutique", price_band="budget", amenities=[], source_url="http://mock",
        fetched_at=datetime(2026, 1, 1, tzinfo=timezone.utc), confidence=0.85,
    ))
    await golden_kb.flush()

    from app.agents import stays as stays_agent
    from app.dal import stays as stays_dal

    candidates = await stays_dal.search(golden_kb, "jaipur", price_bands=["budget"])
    adversarial = next((c for c in candidates if c.id == "stay-adversarial"), None)
    assert adversarial is not None and adversarial.name == payload_name

    # Round through the same StayRecommendation construction + JSON
    # serialization every real pick uses -- never executed, never silently
    # stripped/mangled, never HTML-decoded/re-encoded along the way.
    from app.agents.stays import CityStayPick

    rec = stays_agent._stay_recommendation(CityStayPick(city_id="jaipur", city_name="Jaipur", top=adversarial), None)
    dumped = rec.model_dump(mode="json")
    assert dumped["primary_stay"] == payload_name
    import json

    reparsed = json.loads(json.dumps(dumped))
    assert reparsed["primary_stay"] == payload_name


# --- EV-P5-X04: full-plan token audit --------------------------------------------


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.parametrize("persona_name", list(GOLDEN_PERSONAS.keys()))
async def test_p5_x04_full_plan_token_and_call_audit(golden_kb, async_session_maker, persona_name):
    trip_id = f"golden-{persona_name}"
    from app.db.models import Trip

    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()

    from app.orchestrator.blackboard import Blackboard
    from app.orchestrator.bus import EventBus
    from app.orchestrator.engine import _make_context, run_until_wait
    from app.orchestrator.persistence import save_checkpoint

    inner_gw = _replay_gateway()
    call_count = 0
    orig_call = inner_gw.call

    async def counting_call(**kwargs):
        nonlocal call_count
        call_count += 1
        return await orig_call(**kwargs)

    inner_gw.call = counting_call

    bus = EventBus(async_session_maker)
    ctx = _make_context(async_session_maker, bus, inner_gw, always_ok_client_factory())
    bb = Blackboard(trip_id=trip_id, profile=GOLDEN_PERSONAS[persona_name], state="PROFILE_FREEZE")
    await save_checkpoint(async_session_maker, bb)
    bb = await run_until_wait(bb, ctx, async_session_maker)

    assert bb.state == "DONE"
    total_tokens = sum(bb.token_spend.values())
    assert call_count <= 28, f"{persona_name}: {call_count} calls > 28"
    assert total_tokens <= 50_000, f"{persona_name}: {total_tokens} tokens > 50,000"

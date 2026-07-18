"""Phase 4 §4.8/§6: Golden trips v0. Three scripted personas (fixed,
fully-specified TravellerProfiles -- see evals/golden_trips/personas.py) run
PROFILE_FREEZE -> DONE against the deterministic golden_kb, replaying LLM
fixtures recorded once via `scripts/record_fixtures.py --target golden`.

Deterministic assertions per §4.8: constraints satisfied (dates/budget band
honoured in route choice, mobility -> no stair-heavy sites, Jain -> pending
food section with no violating picks), zero closed-day placements, drive
caps respected, hallucination gate clean, plan JSON validates against schema.
"""

from pathlib import Path

import pytest
from fixtures.mock_http import always_ok_client_factory

from app.db.models import Trip
from app.llm.client import LLMGateway
from app.llm.fixtures import FixtureStore
from app.orchestrator.blackboard import Blackboard
from app.orchestrator.bus import EventBus
from app.orchestrator.engine import _make_context, run_until_wait
from app.orchestrator.persistence import save_checkpoint
from evals.golden_trips.personas import GOLDEN_PERSONAS

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "llm"


def _replay_gateway() -> LLMGateway:
    return LLMGateway(
        mode="replay",
        adapter_factories={},
        budgeters={},
        fixture_store=FixtureStore(FIXTURES_DIR),
        log_call=None,
    )


async def _run_persona(persona_name: str, golden_kb, async_session_maker) -> Blackboard:
    trip_id = f"golden-{persona_name}"
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()

    bus = EventBus(async_session_maker)
    gw = _replay_gateway()
    ctx = _make_context(async_session_maker, bus, gw, always_ok_client_factory())
    bb = Blackboard(trip_id=trip_id, profile=GOLDEN_PERSONAS[persona_name], state="PROFILE_FREEZE")
    await save_checkpoint(async_session_maker, bb)
    return await run_until_wait(bb, ctx, async_session_maker)


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.parametrize("persona_name", ["international_couple", "domestic_weekender", "multigen_family", "backpacker_solo_female", "luxury"])
async def test_p4_golden_trip_reaches_done_with_a_full_plan(golden_kb, async_session_maker, persona_name):
    bb = await _run_persona(persona_name, golden_kb, async_session_maker)

    assert bb.state == "DONE", f"{persona_name}: expected DONE, got {bb.state} (error={bb.error})"
    assert bb.draft_plan is not None
    expected_days = GOLDEN_PERSONAS[persona_name].fundamentals.trip_duration.value
    assert len(bb.draft_plan.days) == expected_days, (
        f"{persona_name}: expected {expected_days} days, got {len(bb.draft_plan.days)}"
    )
    for day in bb.draft_plan.days:
        assert day.theme
        assert day.rationale
        real_activities = [a for a in day.activities if not a.name.startswith("Free time")]
        for act in real_activities:
            assert act.kb_ids, f"{persona_name} day {day.day_number}: {act.name!r} has no kb_ids"


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.inv("INV-1")
@pytest.mark.parametrize("persona_name", ["international_couple", "domestic_weekender", "multigen_family", "backpacker_solo_female", "luxury"])
async def test_p4_golden_trip_hallucination_gate_clean(golden_kb, async_session_maker, persona_name):
    bb = await _run_persona(persona_name, golden_kb, async_session_maker)
    assert bb.gate_incidents == [], f"{persona_name}: unexpected gate incidents {bb.gate_incidents}"


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.ec("EC-C-03")
@pytest.mark.parametrize("persona_name", ["international_couple", "domestic_weekender", "multigen_family", "backpacker_solo_female", "luxury"])
async def test_p4_golden_trip_zero_closed_day_placements(golden_kb, async_session_maker, persona_name):
    """Hawa Mahal (closed Monday in the golden KB) must never appear if any
    of this persona's itinerary days land on a Monday."""
    bb = await _run_persona(persona_name, golden_kb, async_session_maker)
    # We don't track calendar dates on the final Day model, but the
    # deterministic working state does -- cross-check against it.
    working_by_day = {d["day_number"]: d for d in bb.itinerary_working}
    for day in bb.draft_plan.days:
        working = working_by_day.get(day.day_number)
        if working is None:
            continue
        from datetime import date as _date

        the_date = _date.fromisoformat(working["date"])
        if the_date.weekday() == 0:  # Monday
            names = {a.name for a in day.activities}
            assert "Hawa Mahal" not in names


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.ec("EC-A-13")
@pytest.mark.inv("INV-2")
async def test_p4_multigen_family_no_stair_heavy_sites(golden_kb, async_session_maker):
    """Persona 3's mobility constraint ("avoid stairs and long climbs") must
    result in zero wheelchair-inaccessible sites scheduled."""
    bb = await _run_persona("multigen_family", golden_kb, async_session_maker)
    assert bb.hard_constraints["accessibility_required"] is True

    inaccessible_names = {"Jagdish Temple", "Monsoon Palace", "Mehrangarh Fort", "Jaisalmer Fort", "Patwon ki Haveli"}
    for day in bb.draft_plan.days:
        for act in day.activities:
            assert act.name not in inaccessible_names, f"stair-heavy site {act.name!r} scheduled for the mobility-limited persona"


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.ec("EC-A-14")
async def test_p4_multigen_family_jain_diet_food_section_never_violates(golden_kb, async_session_maker):
    """Phase 5: Food & Dining is real now -- every meal pick for the Jain
    persona must carry the dietary_jain reliability tag (INV-2: a dietary
    miss is a bug, never a preference miss), not merely be absent."""
    bb = await _run_persona("multigen_family", golden_kb, async_session_maker)
    assert "jain" in bb.hard_constraints["dietary"]
    meals = [m for day in bb.draft_plan.days for m in day.meals]
    for meal in meals:
        assert meal.dietary_confirmed, f"{meal.restaurant_name} was not dietary-confirmed for a Jain persona"


@pytest.mark.phase4
@pytest.mark.asyncio
@pytest.mark.ec("EC-C-01")
@pytest.mark.parametrize("persona_name", ["international_couple", "domestic_weekender", "multigen_family", "backpacker_solo_female", "luxury"])
async def test_p4_golden_trip_drive_caps_respected(golden_kb, async_session_maker, persona_name):
    bb = await _run_persona(persona_name, golden_kb, async_session_maker)
    cap = bb.hard_constraints["trip_duration"] * bb.hard_constraints["max_drive_hours_per_day"]
    chosen = next((c for c in bb.route_candidates if c.candidate_id == bb.chosen_route_id), None)
    assert chosen is not None
    assert chosen.total_road_hours <= cap + 1e-9


@pytest.mark.phase4
@pytest.mark.asyncio
async def test_p4_golden_trip_plan_document_round_trips_through_schema(golden_kb, async_session_maker):
    """Plan JSON validates against the PlanDocument schema (it's already a
    Pydantic model at this point, but round-trip through JSON to prove the
    serialized form -- what the API actually ships -- is schema-valid too)."""
    from app.models.plan import PlanDocument

    bb = await _run_persona("domestic_weekender", golden_kb, async_session_maker)
    dumped = bb.draft_plan.model_dump(mode="json")
    revalidated = PlanDocument.model_validate(dumped)
    assert revalidated == bb.draft_plan

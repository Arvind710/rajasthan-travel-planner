"""evals.md Suite F -- Taste Critic Agent (EC-F-10...12 + the phase's own
named "planted generic day" integration test + the $0.05/plan spend cap).
Uses the same ScriptedAdapter/AlwaysDownAdapter pattern Phase 3's tests
already established (app/llm/client.py's `mode="record"` + a throwaway
`tmp_path` fixture store -- never touches the committed golden fixtures).
"""

import uuid

import pytest

from app.agents import critic as critic_agent
from app.agents.schemas import CriticFinding
from app.dal.scoring import Dials
from app.llm.adapters.base import AdapterResult
from app.llm.budgeter import TokenBudgeter
from app.llm.client import LLMGateway
from app.llm.config import LIMITS
from app.llm.counter_store import InMemoryCounterStore
from app.llm.fixtures import FixtureStore
from app.llm.types import LLMProviderError, ModelTier
from app.models.traveller import BudgetProfile, Provenance, Slot, TravellerProfile
from app.orchestrator.blackboard import Blackboard
from app.orchestrator.bus import EventBus
from app.orchestrator.engine import run_state
from app.orchestrator.states import CriticLoopHandler, EngineContext


def _explicit(value):
    return Slot(value=value, status=Provenance.explicit)


class ScriptedAdapter:
    def __init__(self, texts: list[str]) -> None:
        self.texts = list(texts)
        self.calls = 0

    async def complete(self, *, system, user, model, max_tokens) -> AdapterResult:
        self.calls += 1
        text = self.texts[min(self.calls - 1, len(self.texts) - 1)]
        return AdapterResult(text=text, prompt_tokens=200, completion_tokens=100)


class AlwaysDownAdapter:
    async def complete(self, *, system, user, model, max_tokens) -> AdapterResult:
        raise LLMProviderError("OpenAI is down")


def _make_gateway(*, groq_adapter, openai_adapter, tmp_path) -> LLMGateway:
    return LLMGateway(
        mode="record",
        adapter_factories={ModelTier.GROQ_70B: lambda: groq_adapter, ModelTier.OPENAI_MINI: lambda: openai_adapter},
        budgeters={
            ModelTier.GROQ_70B: TokenBudgeter("groq-70b", LIMITS[ModelTier.GROQ_70B], InMemoryCounterStore()),
            ModelTier.OPENAI_MINI: TokenBudgeter("openai-mini", LIMITS[ModelTier.OPENAI_MINI], InMemoryCounterStore()),
        },
        fixture_store=FixtureStore(tmp_path),
        log_call=None,
    )


def _one_day_blackboard(trip_id: str, *, generic: bool) -> Blackboard:
    rationale = "Day 1: visit forts, lunch, market." if generic else "A slow morning at Amber Fort before the crowds."
    bb = Blackboard(
        trip_id=trip_id,
        state="CRITIC_LOOP",
        profile_frozen=TravellerProfile(),
        route={"city_sequence": ["Jaipur"], "nights_per_city": {"Jaipur": 1}, "city_id_by_name": {"Jaipur": "jaipur"}, "why": "test route", "rejected": []},
        itinerary_working=[{
            "day_number": 1, "city_id": "jaipur", "city_name": "Jaipur", "date": "2026-11-20",
            "is_recovery": False, "fatigue_score": 3.0,
            "activities": [{
                "entity_id": "attr-amber-fort", "name": "Amber Fort", "time_block": "morning", "start_time": "08:00",
                "duration_minutes": 150, "category": "fort", "reasons": ["scheduled"], "golden_hour": False,
                "is_free_block": False, "protected": False,
            }],
        }],
    )
    bb.candidates["itinerary"] = [{
        "day_number": 1, "city_id": "jaipur", "theme": "Sightseeing day", "rationale": rationale,
        "activities": [{
            "name": "Amber Fort", "time_block": "morning 08:00", "duration": "150 min", "rationale": rationale,
            "kb_ids": ["attr-amber-fort"], "is_free_block": False, "protected": False,
        }],
        "kb_ids": ["attr-amber-fort"],
    }]
    bb.candidates["stays"] = []
    return bb


async def _make_ctx(async_session_maker, gw, trip_id: str) -> EngineContext:
    from app.db.models import Trip

    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()

    bus = EventBus(async_session_maker)

    async def _checkpoint(b: Blackboard) -> None:
        return None

    return EngineContext(bus=bus, gateway=gw, checkpoint=_checkpoint, session_factory=async_session_maker)


# --- EC-F-10: invalid target_path, constraint-violating suggestion --------------


@pytest.mark.phase5
@pytest.mark.ec("EC-F-10")
def test_p5_critic_invalid_target_path_dropped_and_logged():
    findings = [
        CriticFinding(dimension="specificity", score=2, issue="vague", severity="blocker", target_path="not_a_real_path", suggested_fix="be specific"),
        CriticFinding(dimension="pacing_fatigue_realism", score=2, issue="too much", severity="major", target_path="days[2]", suggested_fix="cut one activity"),
    ]
    routed, dropped = critic_agent.route_findings(findings)
    assert len(dropped) == 1 and dropped[0].target_path == "not_a_real_path"
    assert len(routed) == 1 and routed[0].domain == "itinerary" and routed[0].day_number == 2


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-10")
@pytest.mark.inv("INV-2")
async def test_p5_critic_stays_rerun_never_violates_the_price_band_constraint(golden_kb):
    """A critic suggestion like "make Jaipur more luxurious" can never
    produce an over-cap pick -- the re-run goes through the SAME
    price-band-filtered deterministic search every ordinary pick uses;
    constraints veto, the critic only advises."""
    profile = TravellerProfile(budget=BudgetProfile())
    dials = Dials()
    result = await critic_agent._rerun_stays_city(
        golden_kb, gateway=None, trip_id="t", city="Jaipur",
        stays=[{"city": "Jaipur", "primary_stay": "Hostel Jaipur"}], city_id_by_name={"Jaipur": "jaipur"},
        profile_frozen=profile, taste_vector={}, dials=dials,
        hard_constraints={"budget_style": "backpacker"}, month=1,
    )
    assert result is not None
    updated, _tokens = result
    # backpacker style only ever sees the "budget" band -- no re-run can
    # smuggle in a splurge/mid_range pick regardless of what a finding asked for.
    assert "budget band" in (updated.get("nightly_rate") or "")


# --- EC-F-11: blockers persisting after 2 loops ship with quality_flags ---------


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-11")
async def test_p5_critic_persisting_blocker_ships_with_visible_quality_flag(async_session_maker, tmp_path):
    """A finding the re-run genuinely can't clear (unroutable target, e.g. a
    'ledger' finding this session's critic never re-runs) survives both
    rounds and ends up in `bb.quality_flags`, visible -- never silently
    dropped, never an infinite loop."""
    finding_json = (
        '{"findings": [{"dimension": "budget_philosophy_fit", "score": 2, '
        '"issue": "spend pattern doesn\'t match splurge philosophy", "severity": "blocker", '
        '"target_path": "ledger", "suggested_fix": "rebalance"}]}'
    )
    groq = ScriptedAdapter([])  # never called -- "ledger" isn't an actionable re-run domain
    openai = ScriptedAdapter([finding_json, finding_json])  # same blocker both rounds
    gw = _make_gateway(groq_adapter=groq, openai_adapter=openai, tmp_path=tmp_path)
    trip_id = f"critic-f11-{uuid.uuid4().hex[:8]}"
    ctx = await _make_ctx(async_session_maker, gw, trip_id)
    bb = _one_day_blackboard(trip_id, generic=False)

    result1 = await run_state("CRITIC_LOOP", CriticLoopHandler(), bb, ctx)
    assert result1.next_state == "CRITIC_LOOP"  # blocker unresolved, loop continues
    bb.record_transition("CRITIC_LOOP")
    result2 = await run_state("CRITIC_LOOP", CriticLoopHandler(), bb, ctx)

    assert bb.critic_round == 2
    assert result2.next_state == "VERIFY"  # hard stop at 2 rounds, never a 3rd
    assert bb.quality_flags, "expected the persisting blocker to surface as a visible quality flag"
    assert any("budget_philosophy_fit" in f for f in bb.quality_flags)


# --- EC-F-12: OpenAI outage -------------------------------------------------------


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-12")
async def test_p5_critic_openai_outage_degrades_to_unreviewed_groq_unaffected(async_session_maker, tmp_path):
    groq = ScriptedAdapter([])  # unused this test
    openai = AlwaysDownAdapter()
    gw = _make_gateway(groq_adapter=groq, openai_adapter=openai, tmp_path=tmp_path)
    trip_id = f"critic-f12-{uuid.uuid4().hex[:8]}"
    ctx = await _make_ctx(async_session_maker, gw, trip_id)
    bb = _one_day_blackboard(trip_id, generic=False)

    result = await run_state("CRITIC_LOOP", CriticLoopHandler(), bb, ctx)
    assert result.next_state == "VERIFY"  # degrades forward, never fails the trip
    assert bb.error is not None and bb.error.get("note") == "unreviewed"
    # Groq's own budgeter/adapter were never touched by this failure.
    assert groq.calls == 0


# --- spend cap: critic <= $0.05/plan ---------------------------------------------


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-12")
async def test_p5_critic_spend_cap_skips_call_and_marks_unreviewed(async_session_maker, tmp_path):
    groq = ScriptedAdapter([])
    openai = ScriptedAdapter(['{"findings": []}'])
    gw = _make_gateway(groq_adapter=groq, openai_adapter=openai, tmp_path=tmp_path)
    trip_id = f"critic-spendcap-{uuid.uuid4().hex[:8]}"
    ctx = await _make_ctx(async_session_maker, gw, trip_id)
    bb = _one_day_blackboard(trip_id, generic=False)
    bb.critic_spend_usd = critic_agent.PER_PLAN_SPEND_CAP_USD  # already at/over cap

    result = await run_state("CRITIC_LOOP", CriticLoopHandler(), bb, ctx)
    assert result.next_state == "VERIFY"
    assert bb.error is not None and bb.error.get("reason") == "spend_cap"
    assert openai.calls == 0  # never even attempted once the cap is hit


# --- the phase's own named acceptance test: planted generic day ------------------


@pytest.mark.phase5
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-10")
async def test_p5_critic_planted_generic_day_yields_specificity_blocker_then_clears(async_session_maker, golden_kb, tmp_path):
    """§6's own acceptance criterion, verbatim: a planted generic day
    ("Day 3: visit forts, lunch, market") yields a specificity blocker on
    the first critic pass; the itinerary re-run addresses it; the finding
    is cleared on the second pass."""
    finding_json = (
        '{"findings": [{"dimension": "specificity", "score": 2, '
        '"issue": "Day 1 reads generic: visit forts, lunch, market, no specifics.", "severity": "blocker", '
        '"target_path": "days[1]", "suggested_fix": "Name the actual site and give a concrete reason it was scheduled."}]}'
    )
    clean_json = '{"findings": []}'
    narrate_json = (
        '{"days": [{"day_number": 1, "theme": "Amber Fort at first light", '
        '"rationale": "Amber Fort itself, scheduled for the cool morning light before the crowds, is today\'s one deliberate focus.", '
        '"activity_rationales": {"Amber Fort": "Amber Fort at 08:00, timed for the quiet morning before tour buses arrive."}}]}'
    )
    groq = ScriptedAdapter([narrate_json])
    openai = ScriptedAdapter([finding_json, clean_json])
    gw = _make_gateway(groq_adapter=groq, openai_adapter=openai, tmp_path=tmp_path)
    trip_id = f"critic-planted-{uuid.uuid4().hex[:8]}"
    ctx = await _make_ctx(async_session_maker, gw, trip_id)
    bb = _one_day_blackboard(trip_id, generic=True)
    assert "visit forts, lunch, market" in bb.candidates["itinerary"][0]["rationale"]

    # Round 1: blocker found, itinerary day re-narrated, loop continues.
    result1 = await run_state("CRITIC_LOOP", CriticLoopHandler(), bb, ctx)
    assert result1.next_state == "CRITIC_LOOP"
    updated_rationale = bb.candidates["itinerary"][0]["rationale"]
    assert "visit forts, lunch, market" not in updated_rationale
    assert "Amber Fort" in updated_rationale

    # Round 2: the SAME (now-specific) draft is reviewed again -- clean pass.
    bb.record_transition("CRITIC_LOOP")
    result2 = await run_state("CRITIC_LOOP", CriticLoopHandler(), bb, ctx)
    assert result2.next_state == "VERIFY"
    assert bb.quality_flags == []
    assert bb.critic_round == 2

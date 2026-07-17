"""Phase 4 §4.7: hallucination gate. Injects a fake hotel/place name into a
would-be LLM-authored field and asserts the gate strips it and logs an
incident (§6 acceptance: "inject a fake hotel name into an LLM fixture ->
gate strips it and the run still completes, degraded, logged")."""

import pytest

from app.models.plan import Activity, Day, PlanDocument, TripAtAGlance
from app.orchestrator.blackboard import Blackboard
from app.orchestrator.gates import run_hallucination_gate


def _plan_with_real_activity() -> PlanDocument:
    return PlanDocument(
        at_a_glance=TripAtAGlance(city_sequence=["Jaipur"]),
        days=[
            Day(
                day_number=1,
                theme="Forts and palaces",
                rationale="Start early at City Palace before the crowds arrive.",
                activities=[
                    Activity(
                        name="City Palace Jaipur",
                        time_block="morning 08:00",
                        rationale="A real, KB-backed landmark.",
                        kb_ids=["attr-city-palace-jaipur"],
                    )
                ],
                kb_ids=["attr-city-palace-jaipur"],
            )
        ],
    )


@pytest.mark.phase4
@pytest.mark.ec("EC-F-03")
@pytest.mark.inv("INV-1")
@pytest.mark.asyncio
async def test_p4_gate_strips_kb_id_that_does_not_resolve(golden_kb):
    plan = _plan_with_real_activity()
    plan.days[0].activities[0].kb_ids = ["attr-does-not-exist-in-kb"]
    bb = Blackboard(trip_id="gate-1")

    cleaned = await run_hallucination_gate(golden_kb, plan, bb)

    assert cleaned.days[0].activities[0].kb_ids == []
    assert cleaned.days[0].activities[0].name == "Unverified activity (removed)"
    assert len(bb.gate_incidents) == 1
    assert bb.gate_incidents[0]["flagged_mentions"] == ["attr-does-not-exist-in-kb"]


@pytest.mark.phase4
@pytest.mark.ec("EC-F-03")
@pytest.mark.inv("INV-1")
@pytest.mark.asyncio
async def test_p4_gate_strips_free_text_mention_of_a_fake_hotel(golden_kb):
    plan = _plan_with_real_activity()
    plan.days[0].rationale = (
        "Start early at City Palace, then check into the stunning Hotel Zenith Palace for a relaxing evening."
    )
    bb = Blackboard(trip_id="gate-2")

    cleaned = await run_hallucination_gate(golden_kb, plan, bb)

    assert "Hotel Zenith Palace" not in (cleaned.days[0].rationale or "")
    assert any("Hotel Zenith Palace" in inc["flagged_mentions"] for inc in bb.gate_incidents)


@pytest.mark.phase4
@pytest.mark.asyncio
async def test_p4_gate_leaves_a_clean_plan_untouched(golden_kb):
    plan = _plan_with_real_activity()
    bb = Blackboard(trip_id="gate-3")

    cleaned = await run_hallucination_gate(golden_kb, plan, bb)

    assert bb.gate_incidents == []
    assert cleaned.days[0].activities[0].name == "City Palace Jaipur"
    assert cleaned.days[0].rationale == "Start early at City Palace before the crowds arrive."


@pytest.mark.phase4
@pytest.mark.asyncio
async def test_p4_gate_run_still_completes_degraded_when_multiple_violations(golden_kb):
    """A gate violation degrades the plan; it never fails the run."""
    plan = _plan_with_real_activity()
    plan.at_a_glance.trip_theme = "A magical week at the fictional Grand Illusion Resort"
    plan.reasoning.city_sequence_rationale = "We picked this route because of the famous Mirage Fort Hotel."
    plan.days[0].activities[0].kb_ids = ["attr-fake-1"]
    bb = Blackboard(trip_id="gate-4")

    cleaned = await run_hallucination_gate(golden_kb, plan, bb)

    assert cleaned is not None  # completes, doesn't raise
    assert len(bb.gate_incidents) >= 3
    assert "Grand Illusion Resort" not in (cleaned.at_a_glance.trip_theme or "")
    assert "Mirage Fort Hotel" not in (cleaned.reasoning.city_sequence_rationale or "")

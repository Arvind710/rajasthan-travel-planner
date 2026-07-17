"""Phase 4 §4.6: Composer v1 -- pure-code PlanDocument assembly."""

import pytest

from app.agents import composer
from app.orchestrator.blackboard import Blackboard


@pytest.mark.phase4
@pytest.mark.ec("EC-J-01")
@pytest.mark.inv("INV-3")
def test_p4_seasonal_warning_persists_into_the_plan_document():
    """A heat warning raised during CLARIFY (bb.contextual_warnings) must
    survive into the composed plan's reasoning layer, not just a transient
    SSE notice the user could have missed -- "warning persists prominently
    in plan" per edgecase.md EC-J-01. The system never refuses the trip
    outright; the warning has to persist alongside it."""
    bb = Blackboard(trip_id="t-warn")
    bb.contextual_warnings = [
        "Your dates fall in peak heat season (Apr-Jun, often 45C+). "
        "Desert legs like Jaisalmer/Sam dunes are physically tough."
    ]
    bb.route = {"city_sequence": ["Jaisalmer"], "nights_per_city": {"Jaisalmer": 3}, "why": "test", "rejected": []}

    plan = composer.assemble(bb)

    assert plan.reasoning.date_timing_rationale is not None
    assert "heat season" in plan.reasoning.date_timing_rationale


def test_p4_no_warnings_leaves_date_timing_rationale_none():
    bb = Blackboard(trip_id="t-clean")
    bb.route = {"city_sequence": ["Jaipur"], "nights_per_city": {"Jaipur": 3}, "why": "test", "rejected": []}

    plan = composer.assemble(bb)

    assert plan.reasoning.date_timing_rationale is None

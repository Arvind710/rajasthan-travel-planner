"""Composer v1 (Phase 4 §4.6, architecture.md §4.3).

Assembles the `PlanDocument` from what's already on the blackboard --
templating + structure, no new facts. Stays/transport/food/budget sections
are structured `pending` placeholders (their real agents land in Phase 5).
One LLM polish pass tones the at-a-glance headline + reasoning intro.
"""

from app.agents.schemas import ComposerPolishResult
from app.llm.client import LLMGateway
from app.llm.types import ModelTier
from app.models.plan import (
    BudgetLedger,
    Contingencies,
    Day,
    LogisticsDossier,
    PlanDocument,
    PracticalCompanion,
    ReasoningLayer,
    RejectedOption,
    StayRecommendation,
    TripAtAGlance,
)
from app.orchestrator.blackboard import Blackboard

_PENDING_NOTE = "pending -- lands with the full agent roster in Phase 5"


def assemble(bb: Blackboard) -> PlanDocument:
    """Pure code: no LLM call here. Every entity reference already carries
    `kb_ids` from the deterministic itinerary packer (app/agents/itinerary.py)."""
    route = bb.route or {}
    city_sequence: list[str] = route.get("city_sequence", [])
    nights_map: dict[str, int] = route.get("nights_per_city", {})

    days_data = bb.candidates.get("itinerary", [])
    days = [Day.model_validate(d) for d in days_data]

    all_kb_ids = sorted({kid for d in days for kid in d.kb_ids})

    at_a_glance = TripAtAGlance(
        city_sequence=city_sequence,
        nights_per_city=[nights_map.get(c, 0) for c in city_sequence],
        total_budget_estimate=None,  # Budget Agent, Phase 5
        kb_ids=all_kb_ids,
    )

    rejected_options = []
    for line in route.get("rejected", []):
        if ":" in line:
            name, reason = line.split(":", 1)
            rejected_options.append(RejectedOption(option_name=name.strip(), reason=reason.strip()))
        else:
            rejected_options.append(RejectedOption(option_name=line, reason=""))

    # EC-J-01: a seasonal hard warning (e.g. a May desert-heat warning) raised
    # during CLARIFY must persist prominently in the plan itself, not just as
    # a transient SSE notice the user could have missed -- the system never
    # refuses the trip outright, but the warning has to survive to the output.
    date_timing_rationale = "; ".join(bb.contextual_warnings) if bb.contextual_warnings else None

    reasoning = ReasoningLayer(
        city_sequence_rationale=route.get("why"),
        rejected_options=rejected_options,
        date_timing_rationale=date_timing_rationale,
        budget_pace_tradeoffs=None,  # Budget Agent, Phase 5
    )

    stays = [
        StayRecommendation(city=c, primary_stay="pending", rationale=_PENDING_NOTE)
        for c in city_sequence
    ]

    plan = PlanDocument(
        plan_version=1,
        at_a_glance=at_a_glance,
        reasoning=reasoning,
        days=days,
        stays=stays,
        logistics=LogisticsDossier(rationale=_PENDING_NOTE),
        ledger=BudgetLedger(total_estimated=0.0, rationale=_PENDING_NOTE),
        practical=PracticalCompanion(rationale=_PENDING_NOTE),
        contingencies=Contingencies(rationale=_PENDING_NOTE),
    )
    return plan


async def polish(
    gateway: LLMGateway, *, trip_id: str, plan: PlanDocument
) -> tuple[PlanDocument, int]:
    """The one LLM call this phase makes in Composer: tone pass on the
    at-a-glance headline + reasoning intro. Never touches days[] (already
    narrated by the Itinerary Agent) or any pending section."""
    payload = {
        "city_sequence": plan.at_a_glance.city_sequence,
        "nights_per_city": plan.at_a_glance.nights_per_city,
        "routing_why": plan.reasoning.city_sequence_rationale,
        "rejected_options": [r.model_dump() for r in plan.reasoning.rejected_options],
        "day_themes": [d.theme for d in plan.days if d.theme],
    }
    result = await gateway.call(
        agent="compose",
        prompt_id="section",
        payload=payload,
        output_schema=ComposerPolishResult,
        tier=ModelTier.GROQ_70B,
        max_output_tokens=500,
        trip_id=trip_id,
    )
    plan.at_a_glance.trip_theme = result.data.trip_theme
    plan.at_a_glance.best_single_decision = result.data.best_single_decision
    intro = result.data.reasoning_intro
    plan.reasoning.city_sequence_rationale = (
        f"{intro}\n\n{plan.reasoning.city_sequence_rationale}" if plan.reasoning.city_sequence_rationale else intro
    )
    return plan, result.prompt_tokens + result.completion_tokens

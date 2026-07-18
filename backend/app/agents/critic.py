"""Taste Critic Agent (Phase 5 §4.7, architecture.md §4.3) -- the ONLY
OpenAI consumer (`gpt-4o-mini`). Adversarially reviews the full draft plan
against the frozen profile + a fixed 7-dimension rubric, returns structured
findings only -- it never edits the document itself. The orchestrator
(`CriticLoopHandler`) routes each finding's `target_path` to the owning
agent, which re-runs ONLY that section.

Why a critic-driven re-run can never violate a hard constraint (INV-2 over
taste, EC-F-10): every re-run this module triggers either (a) re-narrates an
already-packed, already-constraint-safe itinerary day -- the activity SET
never changes, only theme/rationale prose -- or (b) re-invokes a
deterministic, whitelist-/price-band-filtered pick (stays/transport) with the
SAME hard constraints. The critic's `suggested_fix` text is never interpreted
as a literal edit instruction; `target_path` only selects WHICH section to
re-run, never WHAT to change structurally.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents import itinerary as itinerary_agent
from app.agents import stays as stays_agent
from app.agents.schemas import CriticFinding, CriticReviewResult
from app.dal.scoring import Dials
from app.llm.client import LLMGateway
from app.llm.config import estimate_cost
from app.llm.types import LLMError, ModelTier
from app.models.plan import PlanDocument
from app.models.traveller import TravellerProfile

logger = logging.getLogger(__name__)

RUBRIC_DIMENSIONS = (
    "personalisation",
    "pacing_fatigue_realism",
    "narrative_arc",
    "constraint_compliance",
    "specificity",
    "budget_philosophy_fit",
    "taste_dial_consistency",
)
SEVERITIES = ("blocker", "major", "minor")

# §4.7: "$0.05/plan hard stop -> degrade to `unreviewed` flag". A single
# gpt-4o-mini pass is ~$0.002 (architecture.md §4.4) so this comfortably
# allows the full 2-round loop under normal conditions, but still caps a
# pathological (huge-draft) run rather than trusting token estimates alone.
PER_PLAN_SPEND_CAP_USD = 0.05

_TARGET_PATH_RE = re.compile(r"^days\[(?P<day>\d+)\](\.\w+)?$|^stays(\[(?P<city>[^\]]+)\])?$|^logistics(\.\w+)?$|^ledger$")


@dataclass
class RoutedFinding:
    finding: CriticFinding
    domain: str | None  # itinerary | stays | transport | budget
    day_number: int | None = None
    city: str | None = None


@dataclass
class CriticRoundResult:
    findings: list[CriticFinding] = field(default_factory=list)
    dropped: list[CriticFinding] = field(default_factory=list)  # invalid target_path (EC-F-10)
    cleared: list[CriticFinding] = field(default_factory=list)  # blocker/major we attempted a re-run for
    unreviewed: bool = False
    unreviewed_reason: str | None = None
    tokens: int = 0
    cost_usd: float = 0.0


def validate_target_path(path: str) -> tuple[bool, str | None, int | None, str | None]:
    """EC-F-10: an unrecognized `target_path` is dropped + logged, never
    silently acted on. Returns (valid, domain, day_number, city)."""
    m = _TARGET_PATH_RE.match(path.strip())
    if not m:
        return False, None, None, None
    if path.startswith("days["):
        return True, "itinerary", int(m.group("day")), None
    if path.startswith("stays"):
        return True, "stays", None, m.group("city")
    if path.startswith("logistics"):
        return True, "transport", None, None
    if path == "ledger":
        return True, "budget", None, None
    return False, None, None, None


def route_findings(findings: list[CriticFinding]) -> tuple[list[RoutedFinding], list[CriticFinding]]:
    routed: list[RoutedFinding] = []
    dropped: list[CriticFinding] = []
    for f in findings:
        valid, domain, day_number, city = validate_target_path(f.target_path)
        if not valid:
            dropped.append(f)
            logger.warning("critic_finding_dropped invalid_target_path=%r dimension=%s", f.target_path, f.dimension)
            continue
        routed.append(RoutedFinding(finding=f, domain=domain, day_number=day_number, city=city))
    return routed, dropped


def actionable(routed: list[RoutedFinding]) -> list[RoutedFinding]:
    """§4.7: "blockers must clear, majors best-effort, minors logged" --
    only blocker/major findings against a domain we actually know how to
    re-run get a real attempt; everything else is logged only."""
    return [r for r in routed if r.finding.severity in ("blocker", "major") and r.domain in ("itinerary", "stays")]


async def review(
    gateway: LLMGateway, *, trip_id: str, profile_frozen: TravellerProfile, draft: PlanDocument, round_number: int
) -> tuple[list[CriticFinding], int, float]:
    """One OpenAI gpt-4o-mini call: score the draft against the rubric,
    return findings only."""
    interest_weights = profile_frozen.taste.interest_weights.value or {}
    payload = {
        "profile": {
            "interests": {(k.value if hasattr(k, "value") else str(k)): v for k, v in interest_weights.items()},
            "pace": profile_frozen.taste.pace.value.value if profile_frozen.taste.pace.value else None,
            "iconic_offbeat_dial": profile_frozen.taste.iconic_offbeat_dial.value,
            "luxury_authenticity_dial": profile_frozen.taste.luxury_authenticity_dial.value,
            "crowd_tolerance": profile_frozen.taste.crowd_tolerance.value,
            "budget_style": profile_frozen.budget.budget_style.value.value if profile_frozen.budget.budget_style.value else None,
            "splurge_priorities": profile_frozen.budget.splurge_priorities.value,
            "special_occasion": profile_frozen.party.special_occasion.value,
        },
        "draft": {
            "trip_theme": draft.at_a_glance.trip_theme,
            "days": [
                {
                    "day_number": d.day_number,
                    "theme": d.theme,
                    "rationale": d.rationale,
                    "activities": [{"name": a.name, "rationale": a.rationale} for a in d.activities],
                }
                for d in draft.days
            ],
            "stays": [{"city": s.city, "primary_stay": s.primary_stay, "rationale": s.rationale} for s in draft.stays],
        },
        "rubric_dimensions": list(RUBRIC_DIMENSIONS),
        "round": round_number,
    }
    result = await gateway.call(
        agent="critic",
        prompt_id="review",
        payload=payload,
        output_schema=CriticReviewResult,
        tier=ModelTier.OPENAI_MINI,
        max_output_tokens=1500,
        trip_id=trip_id,
    )
    cost = estimate_cost(result.tier, result.prompt_tokens, result.completion_tokens)
    return result.data.findings, result.prompt_tokens + result.completion_tokens, cost


# --- routed re-runs -------------------------------------------------------------


async def _rerun_itinerary_day(
    session: AsyncSession, gateway: LLMGateway, *, trip_id: str, itinerary_working: list[dict], day_number: int, feedback: str
) -> tuple[dict, int] | None:
    working_day = next((d for d in itinerary_working if d["day_number"] == day_number), None)
    if working_day is None:
        return None
    packed_day = itinerary_agent.packed_day_from_dict(working_day)
    day, tokens = await itinerary_agent.renarrate_day_with_feedback(
        session, gateway, trip_id=trip_id, packed_day=packed_day, feedback=feedback
    )
    return day.model_dump(mode="json"), tokens


async def _rerun_stays_city(
    session: AsyncSession,
    gateway: LLMGateway,
    *,
    trip_id: str,
    city: str,
    stays: list[dict],
    city_id_by_name: dict[str, str],
    profile_frozen: TravellerProfile,
    taste_vector: dict[str, float],
    dials: Dials,
    hard_constraints: dict,
    month: int | None,
) -> tuple[dict, int] | None:
    """Re-invokes the SAME deterministic pick + LLM justify step for one
    city -- the price-band/amenity filters are unchanged, so this can never
    produce an over-cap or inaccessible pick regardless of what the critic
    suggested (INV-2 over taste)."""
    city_id = city_id_by_name.get(city)
    if city_id is None:
        return None
    recs, _splurge, tokens = await stays_agent.build_stays_section(
        session, gateway, trip_id=trip_id, city_sequence=[(city_id, city)],
        profile_frozen=profile_frozen, taste_vector=taste_vector, dials=dials,
        hard_constraints=hard_constraints, month=month,
    )
    if not recs:
        return None
    return recs[0].model_dump(mode="json"), tokens


def _apply_day(itinerary_days: list[dict], updated_day: dict) -> list[dict]:
    return [updated_day if d["day_number"] == updated_day["day_number"] else d for d in itinerary_days]


def _apply_stay(stays: list[dict], updated: dict) -> list[dict]:
    return [updated if s.get("city") == updated.get("city") else s for s in stays]


@dataclass
class CriticApplyResult:
    itinerary_days: list[dict]
    stays: list[dict]
    tokens: int
    cleared: list[CriticFinding]
    attempted_not_cleared: list[CriticFinding]


async def apply_routed_findings(
    session: AsyncSession,
    gateway: LLMGateway,
    *,
    trip_id: str,
    routed: list[RoutedFinding],
    itinerary_days: list[dict],
    itinerary_working: list[dict],
    stays: list[dict],
    city_id_by_name: dict[str, str],
    profile_frozen: TravellerProfile,
    taste_vector: dict[str, float],
    dials: Dials,
    hard_constraints: dict,
    month: int | None,
) -> CriticApplyResult:
    """Executes the real, bounded, deterministic-core re-runs for every
    actionable (blocker/major, itinerary/stays) finding. Majors are
    best-effort -- a re-run that raises or comes back empty is logged and
    counted as "attempted, not cleared," never lets the trip fail."""
    total_tokens = 0
    cleared: list[CriticFinding] = []
    not_cleared: list[CriticFinding] = []

    for routed_finding in actionable(routed):
        f = routed_finding.finding
        try:
            if routed_finding.domain == "itinerary" and routed_finding.day_number is not None:
                result = await _rerun_itinerary_day(
                    session, gateway, trip_id=trip_id, itinerary_working=itinerary_working,
                    day_number=routed_finding.day_number, feedback=f"{f.issue} {f.suggested_fix}",
                )
                if result is None:
                    not_cleared.append(f)
                    continue
                updated_day, tokens = result
                itinerary_days = _apply_day(itinerary_days, updated_day)
                total_tokens += tokens
                cleared.append(f)
            elif routed_finding.domain == "stays" and routed_finding.city:
                result = await _rerun_stays_city(
                    session, gateway, trip_id=trip_id, city=routed_finding.city, stays=stays,
                    city_id_by_name=city_id_by_name, profile_frozen=profile_frozen, taste_vector=taste_vector,
                    dials=dials, hard_constraints=hard_constraints, month=month,
                )
                if result is None:
                    not_cleared.append(f)
                    continue
                updated_stay, tokens = result
                stays = _apply_stay(stays, updated_stay)
                total_tokens += tokens
                cleared.append(f)
            else:
                not_cleared.append(f)
        except LLMError:
            logger.warning("critic_rerun_failed target_path=%r severity=%s", f.target_path, f.severity)
            not_cleared.append(f)

    return CriticApplyResult(
        itinerary_days=itinerary_days, stays=stays, tokens=total_tokens, cleared=cleared, attempted_not_cleared=not_cleared
    )

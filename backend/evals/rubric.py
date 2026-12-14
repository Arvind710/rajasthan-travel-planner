"""Phase 9 §4.1 / EV-P9-02: the deterministic golden-trip rubric scorer.

Extends the pass/fail assertions already proven in
`tests/test_p4_golden_trips.py` / `tests/test_p5_golden_trips_extended.py` /
`tests/test_p9_golden_trips_12.py` into a SCORED report (not just pass/fail)
per phase-9-evaluation-and-launch.md §4.1: "Deterministic rubric per trip
... constraint-satisfaction score, closed-day violations (must be 0),
link-verification coverage (must be 100%), budget-band adherence, diversity
rule compliance, checklist deadline correctness, hallucination-gate
cleanliness."

Run standalone (mirrors scripts/capture_golden_payloads.py's own harness
pattern -- replay-mode, zero live network):

    DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/travel_planner_test \
    PII_ENCRYPTION_KEY=... SUPABASE_JWT_SECRET=... \
    python3 -m evals.rubric

Writes `evals/reports/<date>-p9-golden-rubric.json` -- one row per persona,
each dimension scored 0.0-1.0 (1.0 = fully compliant), plus the raw counts
each score is computed from. A phase gate (§0.5 in evals.md) is "100% of S1
score dimensions at 1.0, S2 dimensions >=0.9" -- this script itself doesn't
enforce that (tests/test_p9_golden_trips_12.py and the existing p4/p5 suites
are the enforcing pass/fail gates); this is the trend-tracking artifact
EV-P9-04's live run and the admin page compare against over time.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/travel_planner_test")
os.environ.setdefault("LLM_MODE", "replay")

BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT / "tests"))

REPORTS_DIR = Path(__file__).resolve().parent / "reports"


def _score_closed_day(bb: Any) -> tuple[float, dict]:
    """1.0 iff zero closed-day placements (Hawa Mahal on a Monday, the same
    mechanism EC-C-03 tests). Walks the deterministic working state's own
    dates, same approach as test_p4_golden_trip_zero_closed_day_placements."""
    working_by_day = {d["day_number"]: d for d in bb.itinerary_working}
    violations = []
    for day in bb.draft_plan.days:
        working = working_by_day.get(day.day_number)
        if working is None:
            continue
        the_date = date.fromisoformat(working["date"])
        if the_date.weekday() == 0:
            names = {a.name for a in day.activities}
            if "Hawa Mahal" in names:
                violations.append(day.day_number)
    return (1.0 if not violations else 0.0), {"violations": violations}


def _score_link_verification_coverage(bb: Any) -> tuple[float, dict]:
    """EV-P5-E07: every link on the plan must carry a `verification` stamp.
    Coverage = classified / total (must be 1.0 -- a partial classification
    with no stamp at all is the failure mode this catches)."""
    total = 0
    classified = 0
    for stay in bb.draft_plan.stays:
        if stay.links:
            total += 1
            if stay.verification is not None:
                classified += 1
    for leg in bb.draft_plan.logistics.legs:
        if leg.links:
            total += 1
            if leg.verification is not None:
                classified += 1
    coverage = 1.0 if total == 0 else classified / total
    return coverage, {"total_links": total, "classified": classified}


def _score_budget_band_adherence(bb: Any) -> tuple[float, dict]:
    """Ledger math must be internally consistent: categories sum to total,
    contingency is exactly 10% of the pre-buffer subtotal (EC-D-04)."""
    ledger = bb.draft_plan.ledger
    if not ledger.categories:
        return 1.0, {"reason": "no ledger categories (infeasible-budget path)"}
    by_name = {c.category: c.amount for c in ledger.categories}
    subtotal = by_name.get("Stay", 0) + by_name.get("Transport", 0) + by_name.get("Food", 0) + by_name.get("Activities", 0)
    contingency = by_name.get("Contingency (10%)", 0)
    computed_total = sum(by_name.values())
    contingency_ok = subtotal == 0 or abs(contingency - subtotal * 0.10) < 1e-6 * max(subtotal, 1)
    total_ok = abs(ledger.total_estimated - computed_total) < 1e-6 * max(computed_total, 1)
    score = 1.0 if (contingency_ok and total_ok) else 0.0
    return score, {"contingency_ok": contingency_ok, "total_ok": total_ok}


def _score_diversity_rule(bb: Any) -> tuple[float, dict]:
    """No day's schedule is dominated (plurality by count) by the same
    category as the immediately preceding day (app/agents/itinerary.py's
    own `prev_day_category` dedup, over ALL non-free activities -- see
    tests/test_p4_itinerary_rules.py for why NOT filtering to >=90-min
    activities first, which both disagreed with the real mechanism and hit
    a non-deterministic set-iteration tie-break bug)."""
    from collections import Counter

    dominants: list[str | None] = []
    for day in bb.itinerary_working:
        cats = [a["category"] for a in day["activities"] if not a["is_free_block"]]
        if not cats:
            dominants.append(None)
            continue
        counts = Counter(cats)
        top = max(counts.values())
        dominants.append(next(c for c in cats if counts[c] == top))
    violations = [i for i in range(len(dominants) - 1) if dominants[i] is not None and dominants[i] == dominants[i + 1]]
    total_transitions = max(1, len(dominants) - 1)
    score = 1.0 - (len(violations) / total_transitions)
    return score, {"dominants": dominants, "violation_transitions": violations}


def _score_checklist_deadlines(bb: Any) -> tuple[float, dict]:
    """Booking checklist must be deadline-sorted (EV-P5 booking-checklist
    check) -- a mis-ordered checklist is a real user-facing defect (they'd
    book things in the wrong order)."""
    deadlines = [item.deadline for item in bb.draft_plan.logistics.booking_checklist]
    sortable = [d or datetime.max.replace(tzinfo=timezone.utc) for d in deadlines]
    sorted_ok = sortable == sorted(sortable)
    return (1.0 if sorted_ok else 0.0), {"item_count": len(deadlines)}


def _score_hallucination_gate(bb: Any) -> tuple[float, dict]:
    """INV-1: zero gate incidents (every entity resolved to a real kb_id)."""
    incidents = bb.gate_incidents or []
    return (1.0 if not incidents else 0.0), {"incidents": incidents}


def _score_constraint_satisfaction(bb: Any) -> tuple[float, dict]:
    """Composite of the hard constraints INV-2 gates on: drive-cap
    respected, dietary 100% confirmed when stated, accessibility honoured
    when required. Each sub-check is binary; the score is the fraction that
    held (so a report shows WHICH constraint failed, not just that one did)."""
    checks: dict[str, bool] = {}

    cap = bb.hard_constraints["trip_duration"] * bb.hard_constraints["max_drive_hours_per_day"]
    chosen = next((c for c in bb.route_candidates if c.candidate_id == bb.chosen_route_id), None)
    checks["drive_cap"] = chosen is not None and chosen.total_road_hours <= cap + 1e-9

    dietary = bb.hard_constraints.get("dietary") or []
    meals = [m for day in bb.draft_plan.days for m in day.meals]
    checks["dietary"] = (not dietary) or all(m.dietary_confirmed for m in meals)

    if bb.hard_constraints.get("accessibility_required"):
        inaccessible_names = {"Jagdish Temple", "Monsoon Palace", "Mehrangarh Fort", "Jaisalmer Fort", "Patwon ki Haveli"}
        scheduled_names = {a.name for day in bb.draft_plan.days for a in day.activities}
        checks["accessibility"] = not (scheduled_names & inaccessible_names)
    else:
        checks["accessibility"] = True

    score = sum(checks.values()) / len(checks)
    return score, checks


def _score_plan_completeness(bb: Any) -> tuple[float, dict]:
    """The gate the other dimensions lean on. Most of them pass vacuously on
    an empty plan (no activities -> no closed-day violation, no meals -> no
    dietary breach): the 2026-07-20 live eval scored a 0-day plan 1.0 on
    every dimension. A plan must exist, match the requested length, have real
    activities every day and no skipped sections before anything else counts;
    score_persona zeroes `overall` when this dimension isn't 1.0."""
    days = list(bb.draft_plan.days) if bb.draft_plan else []
    requested = bb.hard_constraints.get("trip_duration") or 0
    checks = {
        "reached_done": bb.state == "DONE",
        "has_days": len(days) > 0,
        "days_match_request": bool(requested) and len(days) == requested,
        "every_day_has_activities": bool(days) and all(any(not a.is_free_block for a in d.activities) for d in days),
        "no_skipped_sections": not any(f.startswith("section_") and f.endswith("_degraded") for f in bb.quality_flags),
    }
    return sum(checks.values()) / len(checks), {**checks, "days": len(days), "requested": requested}


DIMENSIONS = {
    "plan_completeness": _score_plan_completeness,
    "constraint_satisfaction": _score_constraint_satisfaction,
    "closed_day_violations": _score_closed_day,
    "link_verification_coverage": _score_link_verification_coverage,
    "budget_band_adherence": _score_budget_band_adherence,
    "diversity_rule_compliance": _score_diversity_rule,
    "checklist_deadline_correctness": _score_checklist_deadlines,
    "hallucination_gate_cleanliness": _score_hallucination_gate,
}


async def score_persona(bb: Any) -> dict:
    row: dict[str, Any] = {"state": bb.state, "days": len(bb.draft_plan.days) if bb.draft_plan else 0, "dimensions": {}}
    for name, fn in DIMENSIONS.items():
        score, detail = fn(bb)
        row["dimensions"][name] = {"score": round(score, 4), "detail": detail}
    mean = sum(d["score"] for d in row["dimensions"].values()) / len(row["dimensions"])
    # Gate: an incomplete plan fails outright instead of averaging in the
    # vacuous passes of the other dimensions.
    complete = row["dimensions"]["plan_completeness"]["score"] == 1.0
    row["overall"] = round(mean, 4) if complete else 0.0
    row["complete"] = complete
    return row


async def run_all() -> dict:
    from fixtures.mock_http import always_ok_client_factory
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import (
        AsyncSession,
        async_sessionmaker,
        create_async_engine,
    )

    from app.db.models import Trip
    from app.llm.client import LLMGateway
    from app.llm.fixtures import FixtureStore
    from app.orchestrator.blackboard import Blackboard
    from app.orchestrator.bus import EventBus
    from app.orchestrator.engine import _make_context, run_until_wait
    from app.orchestrator.persistence import save_checkpoint
    from evals.golden_trips.kb_fixture import seed_golden_kb
    from evals.golden_trips.personas import GOLDEN_PERSONAS

    engine = create_async_engine(os.environ["DATABASE_URL"])
    async with engine.begin() as conn:
        tables = (
            await conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename != 'alembic_version'"))
        ).scalars().all()
        if tables:
            await conn.execute(text(f"TRUNCATE TABLE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    Session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with Session() as session:
        await seed_golden_kb(session)
        await session.commit()

    bus = EventBus(Session)
    gw = LLMGateway(mode="replay", adapter_factories={}, budgeters={}, fixture_store=FixtureStore(BACKEND_ROOT / "tests" / "fixtures" / "llm"), log_call=None)
    ctx = _make_context(Session, bus, gw, always_ok_client_factory())

    results: dict[str, Any] = {}
    for name, profile in GOLDEN_PERSONAS.items():
        trip_id = f"golden-{name}"
        async with Session() as session:
            session.add(Trip(id=trip_id))
            await session.commit()
        bb = Blackboard(trip_id=trip_id, profile=profile, state="PROFILE_FREEZE")
        await save_checkpoint(Session, bb)
        bb = await run_until_wait(bb, ctx, Session)
        results[name] = await score_persona(bb)

    await engine.dispose()
    return results


def main() -> None:
    results = asyncio.run(run_all())

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    report = {
        "suite": "p9-golden-rubric",
        "run_at": datetime.now(timezone.utc).isoformat(),
        "persona_count": len(results),
        "personas": results,
        "overall_mean": round(sum(r["overall"] for r in results.values()) / len(results), 4),
    }
    out_path = REPORTS_DIR / f"{date.today().isoformat()}-p9-golden-rubric.json"
    out_path.write_text(json.dumps(report, indent=2, default=str))

    print(f"scored {len(results)} personas -> {out_path}")
    for name, row in results.items():
        flags = [d for d, v in row["dimensions"].items() if v["score"] < 1.0]
        print(f"  {name}: overall={row['overall']:.2f}" + (f" (below 1.0: {flags})" if flags else ""))


if __name__ == "__main__":
    main()

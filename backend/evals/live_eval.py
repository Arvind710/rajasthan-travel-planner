"""Phase 9 §4.1/§6, EV-P9-04: the weekly budgeted LIVE eval -- 2 golden
trips end-to-end against REAL Groq/OpenAI (<=60K Groq tokens, <=$0.02
OpenAI total across both), hallucination-gate + 100% link-classification
checks, plus an LLM-judged rubric (reusing the Taste Critic's 7 dimensions,
scored 0-10 by a dedicated judge call -- see app/prompts/eval_judge/
score_plan.v1.md) appended to evals/reports/ as a trend series.

This is one of only two sanctioned live-LLM consumers in this repo
(evals.md §7; the other is the production smoke suite) -- everything else
in `evals/` runs in replay mode, zero network. Run it manually, or on the
weekly schedule described in the phase doc; never from CI.

Usage (from backend/, with real credentials + a real Postgres the app can
reach):
    LLM_MODE=live DATABASE_URL=... GROQ_API_KEY=... OPENAI_API_KEY=... \
    PII_ENCRYPTION_KEY=... SUPABASE_JWT_SECRET=... \
    python3 -m evals.live_eval

Refuses to run (exits before any network call) if LLM_MODE isn't "live" or
either key is missing -- this script must never silently fall back to
replay mode and report a fake-looking pass.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parent.parent
REPORTS_DIR = Path(__file__).resolve().parent / "reports"

# §6 acceptance criterion: total across BOTH trips, not per-trip.
GROQ_TOKEN_CEILING = 60_000
OPENAI_COST_CEILING_USD = 0.02
MAX_CLARIFY_ROUNDS = 5
# §4.1 regression rule: a live-judged dimension dropping more than this vs
# the trailing mean of prior live runs blocks the next deploy until triaged.
REGRESSION_DROP_THRESHOLD = 1.0

LIVE_PERSONAS = [
    (
        "live-eval-couple",
        "We're a couple planning 6 days in Rajasthan this December, flying into Jaipur. "
        "We love forts and palaces, want a nice boutique or heritage hotel (mid-range budget, "
        "one splurge night is fine), balanced pace, and good food -- we're not vegetarian.",
    ),
    (
        "live-eval-solo-backpacker",
        "Solo trip, 5 days, tight backpacker budget, flying into Jodhpur then wanting to reach "
        "Jaisalmer. I love the desert, photography, and offbeat non-touristy spots over the "
        "classic circuit. Hostels are fine. I'm a woman travelling alone.",
    ),
]


def _require_live_credentials() -> None:
    if os.environ.get("LLM_MODE") != "live":
        print("LLM_MODE is not 'live' -- refusing to run (this script must never silently replay).")
        sys.exit(1)
    missing = [k for k in ("GROQ_API_KEY", "OPENAI_API_KEY") if not os.environ.get(k)]
    if missing:
        print(f"Missing required live credentials: {missing} -- refusing to run.")
        sys.exit(1)


MAX_RESUME_ATTEMPTS = 3
TERMINAL_OR_WAIT_STATES = {"DONE", "FAILED", "CANCELLED", "CLARIFY"}


async def _drive_to_terminal(trip_id: str, message: str, session_factory: Any) -> Any:
    """Real Groq latency for the INTAKE extraction call can approach the
    15s wall-clock budget (app/orchestrator/policies.py's INTAKE policy),
    which "pauses" rather than fails (EC-F-02: friendly, resumable, no
    error set) -- a real, correct, intentional behavior only a LIVE run
    ever exercises (fixture replay is instant). Retry via resume() same as
    a real client would, instead of treating a pause as a dead end."""
    from app.orchestrator import engine

    bb = await engine.start_trip(trip_id, message, session_factory=session_factory)
    resume_attempts = 0
    while bb.state not in TERMINAL_OR_WAIT_STATES and resume_attempts < MAX_RESUME_ATTEMPTS:
        bb = await engine.resume(trip_id, session_factory=session_factory)
        resume_attempts += 1

    rounds = 0
    while bb.state == "CLARIFY" and rounds < MAX_CLARIFY_ROUNDS:
        bb = await engine.submit_message(trip_id, "You decide", session_factory=session_factory)
        rounds += 1
        resume_attempts = 0
        while bb.state not in TERMINAL_OR_WAIT_STATES and resume_attempts < MAX_RESUME_ATTEMPTS:
            bb = await engine.resume(trip_id, session_factory=session_factory)
            resume_attempts += 1
    return bb


async def _judge_plan(gateway: Any, trip_id: str, bb: Any) -> tuple[dict[str, int], float]:
    from app.agents.critic import RUBRIC_DIMENSIONS
    from app.llm.config import estimate_cost
    from app.llm.types import ModelTier
    from evals.live_judge_schemas import LiveJudgeScore

    profile = bb.profile_frozen
    interest_weights = profile.taste.interest_weights.value or {}
    payload = {
        "profile": {
            "interests": {(k.value if hasattr(k, "value") else str(k)): v for k, v in interest_weights.items()},
            "pace": profile.taste.pace.value.value if profile.taste.pace.value else None,
            "iconic_offbeat_dial": profile.taste.iconic_offbeat_dial.value,
            "luxury_authenticity_dial": profile.taste.luxury_authenticity_dial.value,
        },
        "draft": {
            "trip_theme": bb.draft_plan.at_a_glance.trip_theme,
            "days": [
                {"day_number": d.day_number, "theme": d.theme, "rationale": d.rationale}
                for d in bb.draft_plan.days
            ],
            "stays": [{"city": s.city, "primary_stay": s.primary_stay} for s in bb.draft_plan.stays],
        },
        "rubric_dimensions": list(RUBRIC_DIMENSIONS),
    }
    result = await gateway.call(
        agent="eval_judge", prompt_id="score_plan", payload=payload, output_schema=LiveJudgeScore,
        tier=ModelTier.OPENAI_MINI, max_output_tokens=600, trip_id=trip_id,
    )
    cost = estimate_cost(result.tier, result.prompt_tokens, result.completion_tokens)
    return result.data.as_dict(), cost


async def _real_spend_for_trip(session_factory: Any, trip_id: str) -> dict[str, Any]:
    from sqlalchemy import text

    async with session_factory() as session:
        groq_tokens = (
            await session.execute(
                text(
                    "SELECT COALESCE(SUM(prompt_tokens + completion_tokens), 0) FROM llm_calls "
                    "WHERE trip_id = :tid AND tier IN ('GROQ_70B', 'GROQ_8B')"
                ),
                {"tid": trip_id},
            )
        ).scalar_one()
        openai_cost = (
            await session.execute(
                text("SELECT COALESCE(SUM(cost), 0) FROM llm_calls WHERE trip_id = :tid AND tier = 'OPENAI_MINI'"),
                {"tid": trip_id},
            )
        ).scalar_one()
        calls = (
            await session.execute(text("SELECT COUNT(*) FROM llm_calls WHERE trip_id = :tid"), {"tid": trip_id})
        ).scalar_one()
    return {"groq_tokens": int(groq_tokens), "openai_cost_usd": float(openai_cost), "calls": int(calls)}


def _load_trailing_reports(n: int = 5) -> list[dict[str, Any]]:
    if not REPORTS_DIR.exists():
        return []
    reports = sorted(REPORTS_DIR.glob("*-live-eval.json"))[-n:]
    return [json.loads(p.read_text()) for p in reports]


def _check_regression(current: dict[str, dict[str, int]], trailing: list[dict[str, Any]]) -> list[str]:
    """Returns human-readable regression warnings; empty list = clean."""
    if not trailing:
        return []
    warnings = []
    dims = list(next(iter(current.values())).keys()) if current else []
    for persona, scores in current.items():
        for dim in dims:
            history = [
                r["judged_scores"][persona][dim]
                for r in trailing
                if persona in r.get("judged_scores", {}) and dim in r["judged_scores"].get(persona, {})
            ]
            if not history:
                continue
            trailing_mean = sum(history) / len(history)
            drop = trailing_mean - scores[dim]
            if drop > REGRESSION_DROP_THRESHOLD:
                warnings.append(
                    f"{persona}/{dim}: {scores[dim]} vs trailing mean {trailing_mean:.1f} (dropped {drop:.1f})"
                )
    return warnings


async def run() -> dict[str, Any]:
    from app.llm import get_default_gateway
    from app.orchestrator.engine import _default_session_factory
    from evals.rubric import score_persona

    session_factory = _default_session_factory()
    gateway = get_default_gateway()

    from app.db.models import Trip

    results: dict[str, Any] = {}
    judged_scores: dict[str, dict[str, int]] = {}
    cumulative_groq_tokens = 0
    cumulative_openai_cost = 0.0
    ceiling_hit = False

    run_suffix = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")

    for base_trip_id, message in LIVE_PERSONAS:
        trip_id = f"{base_trip_id}-{run_suffix}"
        if ceiling_hit:
            results[trip_id] = {"skipped": True, "reason": "budget ceiling already reached by a prior trip"}
            continue

        async with session_factory() as session:
            session.add(Trip(id=trip_id))
            await session.commit()

        bb = await _drive_to_terminal(trip_id, message, session_factory)
        spend = await _real_spend_for_trip(session_factory, trip_id)
        cumulative_groq_tokens += spend["groq_tokens"]
        cumulative_openai_cost += spend["openai_cost_usd"]

        row: dict[str, Any] = {"final_state": bb.state, "spend": spend}

        if bb.state != "DONE" or bb.draft_plan is None:
            row["error"] = bb.error
            results[trip_id] = row
            continue

        deterministic = await score_persona(bb)
        row["deterministic_rubric"] = deterministic
        row["hallucination_gate_clean"] = bb.gate_incidents == []

        link_dim = deterministic["dimensions"]["link_verification_coverage"]["detail"]
        row["link_classification_coverage"] = (
            1.0 if link_dim["total_links"] == 0 else link_dim["classified"] / link_dim["total_links"]
        )

        judged, judge_cost = await _judge_plan(gateway, trip_id, bb)
        cumulative_openai_cost += judge_cost
        judged_scores[trip_id] = judged
        row["judged_scores"] = judged
        row["judge_cost_usd"] = judge_cost

        results[trip_id] = row

        if cumulative_groq_tokens > GROQ_TOKEN_CEILING or cumulative_openai_cost > OPENAI_COST_CEILING_USD:
            ceiling_hit = True

    trailing = _load_trailing_reports()
    regression_warnings = _check_regression(judged_scores, trailing)

    report = {
        "suite": "live-eval",
        "run_at": datetime.now(timezone.utc).isoformat(),
        "personas": results,
        "judged_scores": judged_scores,
        "cumulative_groq_tokens": cumulative_groq_tokens,
        "cumulative_openai_cost_usd": round(cumulative_openai_cost, 5),
        "groq_ceiling": GROQ_TOKEN_CEILING,
        "openai_ceiling_usd": OPENAI_COST_CEILING_USD,
        "within_budget": cumulative_groq_tokens <= GROQ_TOKEN_CEILING and cumulative_openai_cost <= OPENAI_COST_CEILING_USD,
        "all_hallucination_gate_clean": all(
            r.get("hallucination_gate_clean") for r in results.values() if "hallucination_gate_clean" in r
        ),
        "all_links_100pct_classified": all(
            r.get("link_classification_coverage") == 1.0 for r in results.values() if "link_classification_coverage" in r
        ),
        "regression_warnings": regression_warnings,
    }
    return report


def main() -> None:
    _require_live_credentials()
    report = asyncio.run(run())

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = REPORTS_DIR / f"{date.today().isoformat()}-live-eval.json"
    out_path.write_text(json.dumps(report, indent=2, default=str))

    print(f"Live eval complete -> {out_path}")
    print(f"  Groq tokens: {report['cumulative_groq_tokens']} / {report['groq_ceiling']}")
    print(f"  OpenAI cost: ${report['cumulative_openai_cost_usd']:.5f} / ${report['openai_ceiling_usd']}")
    print(f"  Within budget: {report['within_budget']}")
    print(f"  Hallucination-gate clean (all): {report['all_hallucination_gate_clean']}")
    print(f"  100% link classification (all): {report['all_links_100pct_classified']}")
    if report["regression_warnings"]:
        print("  REGRESSION WARNINGS (blocks next deploy until triaged):")
        for w in report["regression_warnings"]:
            print(f"    - {w}")
    else:
        print("  No regression vs trailing mean.")


if __name__ == "__main__":
    main()

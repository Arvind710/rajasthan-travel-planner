"""Phase 8 §4.4: the read-only aggregate queries behind `/admin`. Split out
from the router so they're independently testable against a seeded DB
without going through HTTP/basic-auth.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.llm.config import LIMITS, PROVIDER_OF

SessionFactory = Callable[[], AsyncSession]

_PROVIDER_LIMITS = {PROVIDER_OF[tier]: limits for tier, limits in LIMITS.items()}


async def cost_and_tokens_by_agent(session_factory: SessionFactory, limit: int = 50) -> list[dict[str, Any]]:
    """Per-plan cost & token breakdown by agent, most-recently-active first."""
    async with session_factory() as session:
        result = await session.execute(
            text(
                """
                SELECT trip_id, agent_name,
                       COUNT(*) AS calls,
                       COALESCE(SUM(prompt_tokens + completion_tokens), 0) AS tokens,
                       COALESCE(SUM(cost), 0) AS cost,
                       MAX(created_at) AS last_call
                FROM llm_calls
                GROUP BY trip_id, agent_name
                ORDER BY last_call DESC
                LIMIT :limit
                """
            ),
            {"limit": limit},
        )
        return [dict(row._mapping) for row in result]


async def agent_latency_percentiles(session_factory: SessionFactory) -> list[dict[str, Any]]:
    """p50/p95 latency per agent, from `llm_calls.latency_ms`."""
    async with session_factory() as session:
        result = await session.execute(
            text(
                """
                SELECT agent_name,
                       COUNT(*) AS calls,
                       percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50_ms,
                       percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95_ms
                FROM llm_calls
                WHERE latency_ms IS NOT NULL
                GROUP BY agent_name
                ORDER BY agent_name
                """
            )
        )
        return [dict(row._mapping) for row in result]


async def plans_per_day(session_factory: SessionFactory, days: int = 30) -> list[dict[str, Any]]:
    """Plans created per day + DONE vs FAILED completion rate. State lives
    inside `plans.blackboard_checkpoint` JSONB (there is no dedicated state
    column on `trips`), hence the `->>'state'` accessor."""
    async with session_factory() as session:
        result = await session.execute(
            text(
                """
                SELECT DATE(t.created_at) AS day,
                       COUNT(DISTINCT t.id) AS trips,
                       COUNT(DISTINCT t.id) FILTER (WHERE p.blackboard_checkpoint ->> 'state' = 'DONE') AS done,
                       COUNT(DISTINCT t.id) FILTER (WHERE p.blackboard_checkpoint ->> 'state' = 'FAILED') AS failed
                FROM trips t
                LEFT JOIN plans p ON p.trip_id = t.id
                GROUP BY DATE(t.created_at)
                ORDER BY day DESC
                LIMIT :days
                """
            ),
            {"days": days},
        )
        return [dict(row._mapping) for row in result]


async def verification_failure_rate_by_domain(
    session_factory: SessionFactory, sample_size: int = 2000
) -> list[dict[str, Any]]:
    """Failure rate (`dead`/`unknown` share) per link domain, over the most
    recent `sample_size` verification checks -- an internal panel, so a
    bounded recent sample is a deliberate, documented tradeoff over an
    exhaustive (and slower) full-table scan."""
    async with session_factory() as session:
        result = await session.execute(
            text(
                """
                SELECT url, status FROM verification_results
                ORDER BY checked_at DESC
                LIMIT :sample_size
                """
            ),
            {"sample_size": sample_size},
        )
        rows = result.fetchall()

    totals: dict[str, int] = defaultdict(int)
    failures: dict[str, int] = defaultdict(int)
    for url, status in rows:
        domain = urlparse(url).netloc.lower() or url
        totals[domain] += 1
        if status in ("dead", "unknown"):
            failures[domain] += 1

    return sorted(
        (
            {
                "domain": domain,
                "checked": total,
                "failures": failures.get(domain, 0),
                "failure_rate": round(failures.get(domain, 0) / total, 3) if total else 0.0,
            }
            for domain, total in totals.items()
        ),
        key=lambda r: r["failure_rate"],
        reverse=True,
    )


async def kb_freshness(session_factory: SessionFactory) -> list[dict[str, Any]]:
    """Per-source last successful run + row deltas, from `ingestion_logs`."""
    async with session_factory() as session:
        result = await session.execute(
            text(
                """
                SELECT DISTINCT ON (source) source, timestamp, records_added, records_updated, failures, message
                FROM ingestion_logs
                ORDER BY source, timestamp DESC
                """
            )
        )
        return [dict(row._mapping) for row in result]


async def budget_consumption(session_factory: SessionFactory) -> list[dict[str, Any]]:
    """Today's Groq/OpenAI spend vs the caps in `app/llm/config.py`."""
    async with session_factory() as session:
        result = await session.execute(
            text(
                """
                SELECT provider, date, requests_used, tokens_used
                FROM llm_budget_counters
                ORDER BY date DESC, provider
                LIMIT 30
                """
            )
        )
        rows = [dict(row._mapping) for row in result]

    for row in rows:
        limits = _PROVIDER_LIMITS.get(row["provider"])
        row["requests_cap"] = limits.rpd if limits else None
        row["tokens_cap"] = limits.tpd if limits else None
    return rows


async def feedback_by_section(session_factory: SessionFactory) -> list[dict[str, Any]]:
    """Plan-quality telemetry: thumbs per section, from `POST /feedback`."""
    async with session_factory() as session:
        result = await session.execute(
            text(
                """
                SELECT section, rating, COUNT(*) AS count
                FROM feedback
                GROUP BY section, rating
                ORDER BY section, rating
                """
            )
        )
        return [dict(row._mapping) for row in result]


# "Major regeneration" threshold for the acceptance-rate definition below --
# a plan revised once or twice is normal iteration; beyond that the intake
# didn't capture taste well enough to call it "accepted as generated".
_MAJOR_REGENERATION_THRESHOLD = 2


async def product_metrics_summary(session_factory: SessionFactory) -> dict[str, Any]:
    """Problem-statement §12 success metrics, computed from `product_events`
    (+ `feedback` for defect-rate/section-thumbs, already covered by
    `feedback_by_section` above -- not duplicated here). Every definition
    below is a documented operationalization of a metric the spec states in
    prose, not a literal spec'd formula -- see each metric's comment."""
    async with session_factory() as session:
        generated = (
            await session.execute(text("SELECT DISTINCT trip_id FROM product_events WHERE name = 'plan_generated'"))
        ).scalars().all()
        saved_or_exported = set(
            (
                await session.execute(
                    text("SELECT DISTINCT trip_id FROM product_events WHERE name IN ('plan_saved', 'plan_exported')")
                )
            )
            .scalars()
            .all()
        )
        regen_counts_rows = (
            await session.execute(
                text(
                    "SELECT trip_id, COUNT(*) AS n FROM product_events "
                    "WHERE name = 'regeneration_requested' GROUP BY trip_id"
                )
            )
        ).all()
        regen_counts = {r.trip_id: r.n for r in regen_counts_rows}

        shown = (
            await session.execute(text("SELECT COUNT(*) FROM product_events WHERE name = 'clarify_questions_shown'"))
        ).scalar_one()
        answered = (
            await session.execute(
                text("SELECT COUNT(*) FROM product_events WHERE name = 'clarify_questions_answered'")
            )
        ).scalar_one()
        abandoned_trips = (
            await session.execute(
                text("SELECT COUNT(DISTINCT trip_id) FROM product_events WHERE name = 'clarify_questions_abandoned'")
            )
        ).scalar_one()
        trips_with_any_clarify = (
            await session.execute(
                text("SELECT COUNT(DISTINCT trip_id) FROM product_events WHERE name = 'clarify_questions_shown'")
            )
        ).scalar_one()

        link_clicks_by_type = (
            await session.execute(
                text(
                    "SELECT COALESCE(properties->>'link_type', 'unknown') AS link_type, COUNT(*) AS n "
                    "FROM product_events WHERE name = 'link_clicked' GROUP BY 1 ORDER BY n DESC"
                )
            )
        ).all()
        total_link_clicks = sum(r.n for r in link_clicks_by_type)

        felt_personal_scores = (
            await session.execute(
                text(
                    "SELECT (properties->>'score')::float AS score FROM product_events "
                    "WHERE name = 'felt_personal_survey' AND properties ? 'score'"
                )
            )
        ).scalars().all()

        defect_reports = (
            await session.execute(text("SELECT COUNT(*) FROM feedback WHERE rating = 'down'"))
        ).scalar_one()

        return_visits = (
            await session.execute(text("SELECT COUNT(DISTINCT trip_id) FROM product_events WHERE name = 'return_visit'"))
        ).scalar_one()
        distinct_owners = (
            await session.execute(
                text("SELECT COUNT(DISTINCT owner_id) FROM product_events WHERE owner_id IS NOT NULL")
            )
        ).scalar_one()

    generated_count = len(generated)
    # Plan acceptance rate: generated AND (saved or exported) AND not
    # "major"-ly revised (<= threshold regeneration requests).
    accepted = sum(
        1
        for trip_id in generated
        if trip_id in saved_or_exported and regen_counts.get(trip_id, 0) <= _MAJOR_REGENERATION_THRESHOLD
    )
    acceptance_rate = accepted / generated_count if generated_count else None

    # Edit depth: median regeneration_requested count across every
    # generated plan (0 for a plan never revised, not just the revised ones
    # -- otherwise the median is biased high).
    all_depths = sorted(regen_counts.get(trip_id, 0) for trip_id in generated)
    if all_depths:
        mid = len(all_depths) // 2
        edit_depth_median = (
            all_depths[mid] if len(all_depths) % 2 else (all_depths[mid - 1] + all_depths[mid]) / 2
        )
    else:
        edit_depth_median = None

    clarify_efficiency = answered / shown if shown else None
    clarify_abandonment_rate = abandoned_trips / trips_with_any_clarify if trips_with_any_clarify else None

    booking_ctr = total_link_clicks / generated_count if generated_count else None
    defect_rate_per_100 = (defect_reports / generated_count) * 100 if generated_count else None
    felt_personal_score = (
        sum(felt_personal_scores) / len(felt_personal_scores) if felt_personal_scores else None
    )
    return_rate = return_visits / distinct_owners if distinct_owners else None

    return {
        "plan_generated_count": generated_count,
        "acceptance_rate": acceptance_rate,
        "edit_depth_median": edit_depth_median,
        "clarify_questions_shown": shown,
        "clarify_questions_answered": answered,
        "clarify_efficiency": clarify_efficiency,
        "clarify_abandonment_rate": clarify_abandonment_rate,
        "link_clicks_by_type": [dict(r._mapping) for r in link_clicks_by_type],
        "booking_ctr_per_plan": booking_ctr,
        "defect_reports": defect_reports,
        "defect_rate_per_100_plans": defect_rate_per_100,
        "felt_personal_score": felt_personal_score,
        "felt_personal_responses": len(felt_personal_scores),
        "return_rate": return_rate,
        "return_visits": return_visits,
        "distinct_owners": distinct_owners,
    }

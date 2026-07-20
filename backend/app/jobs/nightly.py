"""Phase 8 §4.5: nightly/scheduled jobs that operate on already-saved plans
(as opposed to `ingestion/jobs.py`'s KB-scraping cadences, which this module
is deliberately kept separate from -- different concerns, different
dependency direction: this package is free to import `app.*`, ingestion is
not).

Every function here takes a `session_factory` explicitly and is directly
callable (no scheduler needed) -- both so tests can run them synchronously
and so `POST /api/v1/jobs/{name}/run` (an ops-only manual trigger,
`app/api/maintenance.py`) can invoke the exact same code the scheduler
does.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Attraction,
    Experience,
    LLMBudgetCounter,
    PlanRecord,
    Restaurant,
    RoyalExperience,
    Stay,
)

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], AsyncSession]

# Every entity table a plan node's `kb_ids` might reference -- the plan tree
# doesn't record which table an id came from (same gap `app/export/maps.py`
# works around), so the tombstone check tries each.
_ENTITY_TABLES = (Stay, Attraction, Restaurant, RoyalExperience, Experience)


def _collect_kb_ids(node: Any, out: set[str]) -> None:
    if isinstance(node, dict):
        kb_ids = node.get("kb_ids")
        if isinstance(kb_ids, list):
            out.update(x for x in kb_ids if isinstance(x, str))
        for value in node.values():
            _collect_kb_ids(value, out)
    elif isinstance(node, list):
        for item in node:
            _collect_kb_ids(item, out)


async def find_tombstoned_entities(session: AsyncSession, document: dict[str, Any]) -> list[dict[str, Any]]:
    """EC-E-05/EC-G-07: which of this plan's referenced KB entities are now
    `defunct` (tombstoned by ingestion, never hard-deleted)."""
    kb_ids: set[str] = set()
    _collect_kb_ids(document, kb_ids)
    if not kb_ids:
        return []

    flags: list[dict[str, Any]] = []
    for model in _ENTITY_TABLES:
        result = await session.execute(
            select(model.id, model.name, model.city_id).where(model.id.in_(kb_ids), model.defunct.is_(True))
        )
        for row in result:
            flags.append(
                {
                    "kb_id": row.id,
                    "name": row.name,
                    "city_id": row.city_id,
                    "table": model.__tablename__,
                    "detected_at": datetime.now(timezone.utc).isoformat(),
                }
            )
    return flags


async def run_nightly_link_recheck(session_factory: SessionFactory) -> dict[str, int]:
    """For every saved (DONE) plan: flags newly-tombstoned entities onto
    `PlanRecord.stale_entity_flags` (never removes an existing flag here --
    that only happens via the one-tap replacement, `app/api/maintenance.py`).
    A flag already recorded for a `kb_id` is left with its original
    `detected_at` rather than refreshed on every run."""
    checked = 0
    newly_flagged_plans = 0

    async with session_factory() as session:
        result = await session.execute(select(PlanRecord))
        rows = list(result.scalars())

    for row in rows:
        if not row.blackboard_checkpoint or row.blackboard_checkpoint.get("state") != "DONE":
            continue
        checked += 1

        async with session_factory() as session:
            new_flags = await find_tombstoned_entities(session, row.document)
        if not new_flags:
            continue

        existing_ids = {f["kb_id"] for f in (row.stale_entity_flags or [])}
        additions = [f for f in new_flags if f["kb_id"] not in existing_ids]
        if not additions:
            continue

        async with session_factory() as session:
            fresh = await session.get(PlanRecord, row.id)
            if fresh is not None:
                fresh.stale_entity_flags = [*(fresh.stale_entity_flags or []), *additions]
                await session.commit()
        newly_flagged_plans += 1

    logger.info("nightly_link_recheck checked=%d newly_flagged=%d", checked, newly_flagged_plans)
    return {"checked": checked, "newly_flagged": newly_flagged_plans}


CLARIFY_ABANDONMENT_THRESHOLD_HOURS = 2


async def mark_abandoned_clarify_trips(session_factory: SessionFactory) -> int:
    """§12 "clarify_questions_abandoned": a trip whose checkpoint has sat in
    CLARIFY (a wait-state -- it only leaves on the next `submit_message`)
    for longer than the threshold is scored as abandoned, once. Fires
    `app.metrics.record_event`, guarded against re-firing on a later
    nightly run for the same trip (checks for an existing event first --
    the trip could plausibly still answer days later, which would then
    correctly NOT re-count as a second abandonment)."""
    from app.db.models import ProductEvent
    from app.metrics import record_event

    cutoff = datetime.now(timezone.utc).timestamp() - CLARIFY_ABANDONMENT_THRESHOLD_HOURS * 3600

    async with session_factory() as session:
        result = await session.execute(select(PlanRecord))
        rows = list(result.scalars())

        already_marked_result = await session.execute(
            select(ProductEvent.trip_id).where(ProductEvent.name == "clarify_questions_abandoned")
        )
        already_marked = {r for r in already_marked_result.scalars() if r is not None}

    marked = 0
    for row in rows:
        checkpoint = row.blackboard_checkpoint or {}
        if checkpoint.get("state") != "CLARIFY" or row.trip_id in already_marked:
            continue
        checkpoint_at_raw = checkpoint.get("checkpoint_at")
        if not checkpoint_at_raw:
            continue
        checkpoint_at = datetime.fromisoformat(checkpoint_at_raw)
        if checkpoint_at.timestamp() >= cutoff:
            continue
        await record_event(
            session_factory, "clarify_questions_abandoned", trip_id=row.trip_id,
            properties={"round": checkpoint.get("clarify_round")},
        )
        marked += 1

    logger.info("nightly_clarify_abandonment marked=%d", marked)
    return marked


async def audit_budget_counter_reset(session_factory: SessionFactory) -> list[str]:
    """Sanity audit for the daily LLM budget counters: a negative value
    would mean the atomic upsert (`PostgresCounterStore.increment`) is
    broken -- structurally shouldn't happen, worth monitoring anyway since
    the whole per-plan budget ceiling (INV-5) depends on this being right."""
    async with session_factory() as session:
        result = await session.execute(select(LLMBudgetCounter))
        rows = list(result.scalars())

    anomalies = [
        f"{row.provider}/{row.date}: negative counter (requests={row.requests_used}, tokens={row.tokens_used})"
        for row in rows
        if row.requests_used < 0 or row.tokens_used < 0
    ]
    if anomalies:
        logger.warning("llm_budget_counter_audit anomalies=%s", anomalies)
    else:
        logger.info("llm_budget_counter_audit clean rows=%d", len(rows))
    return anomalies

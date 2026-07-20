"""Phase 8 §4.5: "activate the APScheduler registry" -- actually starting
the scheduler (Phase 2's `ingestion/jobs.py` KB-refresh cadences, plus this
phase's plan-maintenance cadences) alongside the running app, instead of it
only being importable with nothing ever calling it.

Gated behind `settings.ENABLE_SCHEDULER` (default off) and started from a
FastAPI startup hook, not at import time -- `AsyncIOScheduler` binds to
whatever asyncio event loop is running when `.start()` is called, and
pytest-asyncio gives every test its own loop (CLAUDE.md rule #1's exact
failure mode for any event-loop-bound resource created at import time).
Tests call the job functions in `app/jobs/nightly.py` directly instead of
going through the scheduler at all.
"""

from __future__ import annotations

import logging
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.jobs.nightly import (
    audit_budget_counter_reset,
    mark_abandoned_clarify_trips,
    run_nightly_link_recheck,
)

logger = logging.getLogger(__name__)


def _session_factory() -> Any:
    from app.db.session import async_session_maker

    return async_session_maker


async def _run_link_recheck() -> None:
    await run_nightly_link_recheck(_session_factory())


async def _run_budget_audit() -> None:
    await audit_budget_counter_reset(_session_factory())


async def _run_clarify_abandonment() -> None:
    await mark_abandoned_clarify_trips(_session_factory())


def register_jobs(scheduler: AsyncIOScheduler) -> None:
    scheduler.add_job(
        id="nightly_link_recheck",
        func=_run_link_recheck,
        trigger=CronTrigger(hour="3", minute="30"),
        replace_existing=True,
    )
    scheduler.add_job(
        id="llm_budget_counter_audit",
        func=_run_budget_audit,
        trigger=CronTrigger(hour="0", minute="5"),
        replace_existing=True,
    )
    scheduler.add_job(
        id="clarify_abandonment_metrics",
        func=_run_clarify_abandonment,
        trigger=CronTrigger(hour="4", minute="0"),
        replace_existing=True,
    )
    logger.info("Registered Phase 8/9 plan-maintenance cadences in APScheduler.")


_scheduler: AsyncIOScheduler | None = None


def start_scheduler() -> AsyncIOScheduler:
    global _scheduler
    if _scheduler is not None:
        return _scheduler

    scheduler = AsyncIOScheduler()
    register_jobs(scheduler)
    # Phase 2's KB-ingestion cadences (event/advisory refresh, weekly stay
    # price-band refresh) -- previously registered but never started.
    from ingestion.jobs import register_jobs as register_ingestion_jobs

    register_ingestion_jobs(scheduler)
    scheduler.start()
    _scheduler = scheduler
    return scheduler


def stop_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None

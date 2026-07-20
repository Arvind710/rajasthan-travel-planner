"""Phase 8 §4.5/§6: manual trigger for the nightly plan-maintenance jobs --
"(run manually)" per the phase's own acceptance criteria. Same functions
the real APScheduler cadence (`app/jobs/registry.py`, cron 03:30/00:05
UTC) calls; this script just calls them once, synchronously, on demand.

Usage: `DATABASE_URL=... PII_ENCRYPTION_KEY=... python scripts/run_nightly_jobs.py [link-recheck|budget-audit|clarify-abandonment|all]`
"""

from __future__ import annotations

import asyncio
import sys

from app.db.session import async_session_maker
from app.jobs.nightly import (
    audit_budget_counter_reset,
    mark_abandoned_clarify_trips,
    run_nightly_link_recheck,
)


async def main(which: str) -> None:
    if which in ("link-recheck", "all"):
        result = await run_nightly_link_recheck(async_session_maker)
        print(f"link-recheck: {result}")
    if which in ("budget-audit", "all"):
        anomalies = await audit_budget_counter_reset(async_session_maker)
        print(f"budget-audit: {len(anomalies)} anomalies" + (f" -- {anomalies}" if anomalies else ""))
    if which in ("clarify-abandonment", "all"):
        marked = await mark_abandoned_clarify_trips(async_session_maker)
        print(f"clarify-abandonment: {marked} trips marked")


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    asyncio.run(main(which))

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

logger = logging.getLogger(__name__)

# Basic registry for ingestion jobs
# Note: In Phase 2, only manual triggers need to work, but we register the
# cadences defined in architecture.md §3.3.

def register_jobs(scheduler: AsyncIOScheduler):
    # Quarterly: road matrix & monument descriptions
    scheduler.add_job(
        id="ingest_quarterly",
        func="ingestion.__main__:run_source",
        args=["osrm", False, None],
        trigger=CronTrigger(month="1,4,7,10", day="1", hour="3", minute="0"),
        replace_existing=True
    )

    # Monthly: monument hours/prices
    scheduler.add_job(
        id="ingest_monthly",
        func="ingestion.__main__:run_source",
        args=["asi_tickets", False, None],
        trigger=CronTrigger(day="1", hour="2", minute="0"),
        replace_existing=True
    )

    # Weekly: hotel price bands & review scores
    scheduler.add_job(
        id="ingest_weekly",
        func="ingestion.__main__:run_source",
        args=["google_places", False, None],
        trigger=CronTrigger(day_of_week="sun", hour="4", minute="0"),
        replace_existing=True
    )

    # Daily: events/advisories
    scheduler.add_job(
        id="ingest_daily",
        func="ingestion.__main__:run_source",
        args=["mehrangarh_trust", False, None],
        trigger=CronTrigger(hour="1", minute="0"),
        replace_existing=True
    )

    logger.info("Registered ingestion cadences in APScheduler.")

def get_scheduler() -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler()
    register_jobs(scheduler)
    return scheduler

if __name__ == "__main__":
    scheduler = get_scheduler()
    scheduler.print_jobs()

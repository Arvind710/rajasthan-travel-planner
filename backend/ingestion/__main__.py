import argparse
import asyncio
import logging
import os

from dotenv import load_dotenv

# Load root .env
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), '.env'))

import importlib  # noqa: E402 - must follow load_dotenv() above

from app.db.models import IngestionLog  # noqa: E402
from app.db.session import async_session_maker  # noqa: E402

from .core.client import PoliteClient  # noqa: E402
from .core.loader import Loader  # noqa: E402
from .core.raw_store import DiskPressureError, RawStore  # noqa: E402

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

async def run_source(source_name: str, offline: bool, limit: int | None):
    try:
        mod = importlib.import_module(f"ingestion.sources.{source_name}")
        source = mod.source
    except Exception as e:
        logger.error(f"Failed to load source {source_name}: {e}")
        return

    raw_store = RawStore()

    if not offline:
        client = PoliteClient()
        tasks = source.discover()
        count = 0
        for task in tasks:
            if limit and count >= limit:
                break
            try:
                raw_rec = await source.fetch(task, client)
                raw_store.save(raw_rec)
                count += 1
            except DiskPressureError as e:
                # EC-E-14/EV-P8-10: halt cleanly (don't keep attempting more
                # saves that will fail identically), file a visible alarm
                # (surfaced in /admin's KB-freshness panel), and stop --
                # never a partial/silent failure.
                alarm_msg = f"ALARM: ingestion halted for {source.name} -- {e}"
                logger.error(alarm_msg)
                async with async_session_maker() as session:
                    session.add(
                        IngestionLog(source=source.name, records_added=0, records_updated=0, failures=1, message=alarm_msg)
                    )
                    await session.commit()
                await client.close()
                return
            except Exception as e:
                logger.error(f"Fetch failed for {task.url}: {e}", exc_info=True)
        await client.close()

    # Parse and load
    async with async_session_maker() as session:
        loader = Loader(session, source.name)

        normalized_records = []
        count = 0
        for raw_rec in raw_store.iter_source(source.name):
            if limit and count >= limit:
                break
            try:
                recs = source.parse(raw_rec)
                normalized_records.extend(recs)
                count += 1
            except Exception as e:
                logger.error(f"Parse failed for {raw_rec.url}: {e}")

        if normalized_records:
            await loader.load(normalized_records)
            logger.info(f"Loaded {len(normalized_records)} records into KB for {source.name}")
        else:
            logger.info("No records to load.")

async def status():
    # Show ingestion logs
    from sqlalchemy import select

    from app.db.models import IngestionLog
    async with async_session_maker() as session:
        stmt = select(IngestionLog).order_by(IngestionLog.timestamp.desc()).limit(10)
        res = await session.execute(stmt)
        logs = res.scalars().all()
        for log in logs:
            print(f"{log.timestamp.isoformat()} | {log.source} | added: {log.records_added} | updated: {log.records_updated} | failed: {log.failures}")

def main():
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command")

    run_parser = subparsers.add_parser("run")
    run_parser.add_argument("source", type=str)
    run_parser.add_argument("--offline", action="store_true")
    run_parser.add_argument("--limit", type=int, default=None)

    subparsers.add_parser("status")

    args = parser.parse_args()
    if args.command == "run":
        asyncio.run(run_source(args.source, args.offline, args.limit))
    elif args.command == "status":
        asyncio.run(status())

if __name__ == "__main__":
    main()

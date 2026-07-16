import asyncio

from app.db.session import async_session_maker
from ingestion.core.client import PoliteClient
from ingestion.core.loader import Loader
from ingestion.sources.archive_gutenberg import source as ag
from ingestion.sources.mehrangarh_trust import source as mt
from ingestion.sources.osm_overpass import source as os
from ingestion.sources.reddit import source as rs
from ingestion.sources.rtdc import source as rtdc
from ingestion.sources.wikipedia_festivals import source as dp


async def run_all():
    async with async_session_maker() as session:
        client = PoliteClient()
        try:
            # reddit
            try:
                print("Running Reddit scraper...")
                loader = Loader(session, rs.name)
                for task in rs.discover():
                    raw = await rs.fetch(task, client)
                    norm = rs.parse(raw)
                    await loader.load(norm)
            except Exception as e:
                print(f"Reddit failed: {e}")

            # overpass
            try:
                print("Running Overpass scraper...")
                loader = Loader(session, os.name)
                for task in os.discover():
                    raw = await os.fetch(task, client)
                    norm = os.parse(raw)
                    await loader.load(norm)
            except Exception as e:
                print(f"Overpass failed: {e}")

            # gutenberg
            try:
                print("Running Archive Gutenberg scraper...")
                loader = Loader(session, ag.name)
                for task in ag.discover():
                    raw = await ag.fetch(task, client)
                    norm = ag.parse(raw)
                    await loader.load(norm)
            except Exception as e:
                print(f"Archive Gutenberg failed: {e}")

            # rtdc
            try:
                print("Running RTDC scraper...")
                loader = Loader(session, rtdc.name)
                for task in rtdc.discover():
                    raw = await rtdc.fetch(task, client)
                    norm = rtdc.parse(raw)
                    await loader.load(norm)
            except Exception as e:
                print(f"RTDC failed: {e}")

            # mehrangarh_trust
            try:
                print("Running Mehrangarh Trust scraper...")
                loader = Loader(session, mt.name)
                for task in mt.discover():
                    raw = await mt.fetch(task, client)
                    norm = mt.parse(raw)
                    await loader.load(norm)
            except Exception as e:
                print(f"Mehrangarh Trust failed: {e}")

            # wikipedia_festivals
            try:
                print("Running Wikipedia Festivals scraper...")
                loader = Loader(session, dp.name)
                for task in dp.discover():
                    raw = await dp.fetch(task, client)
                    norm = dp.parse(raw)
                    await loader.load(norm)
            except Exception as e:
                print(f"Wikipedia Festivals failed: {e}")

            print("Ingestion complete.")
        finally:
            await client.close()

if __name__ == "__main__":
    asyncio.run(run_all())

import asyncio

from app.db.session import async_session_maker
from ingestion.core.client import PoliteClient
from ingestion.core.loader import Loader
from ingestion.sources.osm_overpass import source as os


async def run_overpass():
    async with async_session_maker() as session:
        client = PoliteClient()
        try:
            print("Running Overpass scraper...")
            loader = Loader(session, os.name)
            for task in os.discover():
                raw = await os.fetch(task, client)
                norm = os.parse(raw)
                await loader.load(norm)
            print("Overpass complete.")
        except Exception as e:
            print(f"Overpass failed: {e}")
        finally:
            await client.close()

if __name__ == "__main__":
    asyncio.run(run_overpass())

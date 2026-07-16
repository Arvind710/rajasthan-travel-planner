import asyncio

from app.db.session import async_session_maker
from ingestion.core.client import PoliteClient
from ingestion.core.loader import Loader
from ingestion.sources.rtdc import source as rtdc


async def run():
    async with async_session_maker() as session:
        client = PoliteClient()
        try:
            loader = Loader(session, rtdc.name)
            for task in rtdc.discover():
                raw = await rtdc.fetch(task, client)
                norm = rtdc.parse(raw)
                print(f"Extracted {len(norm)} experiences.")
                for n in norm:
                    print(n.data["name"], n.data["source_url"])
                await loader.load(norm)
        finally:
            await client.close()

if __name__ == "__main__":
    asyncio.run(run())

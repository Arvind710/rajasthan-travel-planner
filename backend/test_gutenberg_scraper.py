import asyncio

from app.db.session import async_session_maker
from ingestion.core.client import PoliteClient
from ingestion.core.loader import Loader
from ingestion.sources.archive_gutenberg import source as ag


async def run():
    async with async_session_maker() as session:
        client = PoliteClient()
        try:
            loader = Loader(session, ag.name)
            for task in ag.discover():
                raw = await ag.fetch(task, client)
                norm = ag.parse(raw)
                print(f"Extracted {len(norm)} stories.")
                # Show first 5
                for n in norm[:5]:
                    print("-", n.data["name"])
                await loader.load(norm)
        finally:
            await client.close()

if __name__ == "__main__":
    asyncio.run(run())

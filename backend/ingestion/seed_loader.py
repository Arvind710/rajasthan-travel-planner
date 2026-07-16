import asyncio
import json
from datetime import datetime
from pathlib import Path

from app.db.session import async_session_maker

from .core.loader import Loader
from .core.source import NormalizedRecord


async def load_seeds():
    seed_file = Path("ingestion/seeds/seed_minimal.json")
    with open(seed_file, "r") as f:
        data = json.load(f)

    records = []
    for table_name, items in data.items():
        if isinstance(items, list):
            for item in items:
                if "fetched_at" in item and isinstance(item["fetched_at"], str):
                    item["fetched_at"] = datetime.fromisoformat(item["fetched_at"].replace("Z", "+00:00"))
                records.append(NormalizedRecord(
                    table_name=table_name,
                    data=item
                ))

    async with async_session_maker() as session:
        loader = Loader(session, "seed_minimal")
        await loader.load(records)
        print("Seeds loaded successfully.")

if __name__ == "__main__":
    asyncio.run(load_seeds())

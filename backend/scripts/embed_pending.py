import asyncio
import os
import sys

# Add the project root to python path so 'app' can be imported
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from sqlalchemy import select, update

from app.dal.embeddings import embed_batch
from app.db.models import Base
from app.db.session import async_session_maker


async def embed_pending():
    async with async_session_maker() as session:
        for table in Base.metadata.sorted_tables:
            if "embedding" in table.columns and "search_text" in table.columns:
                print(f"Checking pending embeddings for {table.name}...")

                stmt = select(table.c.id, table.c.search_text).where(
                    table.c.embedding.is_(None),
                    table.c.search_text.is_not(None)
                ).limit(100)

                while True:
                    result = await session.execute(stmt)
                    rows = result.fetchall()
                    if not rows:
                        break

                    ids = [r.id for r in rows]
                    texts = [r.search_text for r in rows]

                    print(f"Embedding {len(texts)} rows in {table.name}...")
                    embeddings = embed_batch(texts)

                    for i, eid in enumerate(ids):
                        upd_stmt = update(table).where(table.c.id == eid).values(embedding=embeddings[i])
                        await session.execute(upd_stmt)

                    await session.commit()

        print("Done embedding all pending records.")

if __name__ == "__main__":
    asyncio.run(embed_pending())

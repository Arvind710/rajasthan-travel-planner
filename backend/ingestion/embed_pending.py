"""Backfill embeddings for KB rows that don't have one yet.

Iterates every entity table (anything using EntityEnvelopeMixin), embeds
`search_text` (falling back to `description`, then `name`) for rows where
`embedding IS NULL`, and writes the vector + embedding_version back.
"""
import asyncio

from sqlalchemy import select

from app.dal.embeddings import embed_batch
from app.db import models
from app.db.models import Base, EntityEnvelopeMixin
from app.db.session import async_session_maker

EMBEDDING_VERSION = 1
BATCH_SIZE = 64


def _entity_models():
    for name in dir(models):
        obj = getattr(models, name)
        if (
            isinstance(obj, type)
            and issubclass(obj, Base)
            and issubclass(obj, EntityEnvelopeMixin)
            and obj is not Base
        ):
            yield obj


async def backfill_model(model) -> tuple[int, int]:
    async with async_session_maker() as session:
        result = await session.execute(
            select(model).where(model.embedding.is_(None))
        )
        rows = result.scalars().all()
        if not rows:
            return 0, 0

        embedded = 0
        for i in range(0, len(rows), BATCH_SIZE):
            batch = rows[i : i + BATCH_SIZE]
            texts = [r.search_text or r.description or r.name for r in batch]
            vectors = embed_batch(texts)
            for row, vec in zip(batch, vectors, strict=True):
                row.embedding = vec
                row.embedding_version = EMBEDDING_VERSION
            embedded += len(batch)

        await session.commit()
        return len(rows), embedded


async def main():
    total_pending = 0
    total_embedded = 0
    for model in _entity_models():
        pending, embedded = await backfill_model(model)
        if pending:
            print(f"{model.__tablename__}: embedded {embedded}/{pending}")
        total_pending += pending
        total_embedded += embedded
    print(f"Done. {total_embedded}/{total_pending} rows embedded.")


if __name__ == "__main__":
    asyncio.run(main())

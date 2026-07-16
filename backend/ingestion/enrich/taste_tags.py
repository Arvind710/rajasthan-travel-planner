"""
architecture.md §3.1 specs `taste_tags: (entity_table, entity_id, tag, weight)`
as the substrate the DAL's taste-scoring engine (app/dal/scoring.py) ranks
against. The extraction path (extract_tastes.v1.md prompt + LLMEnricher.
extract_tastes) already existed but had only ever been run as a 3-row demo
(ingestion/llm_enrich.py) - this runs it across every taggable entity in the
KB. Uses GROQ_8B (14K RPD free-tier budget vs GROQ_70B's 950) since this is a
simple fixed-vocabulary classification task, not prose generation, and to
leave the 70B budget for the enrichment tasks that need it.

Idempotent/resumable by construction: an entity is a candidate only if it has
zero existing taste_tags rows, so a rerun only picks up entities a prior run
didn't reach (or that returned zero tags due to a transient LLM failure -
those are retried too since "zero tags" and "not yet processed" are
indistinguishable from taste_tags alone, which is the conservative choice).
"""
import asyncio
import logging

from sqlalchemy import select

from app.db.models import (
    Attraction,
    Event,
    Experience,
    Restaurant,
    Stay,
    TagVocab,
    TasteTag,
    Viewpoint,
    WildlifePark,
)
from app.db.session import async_session_maker
from app.llm import ModelTier
from ingestion.core.llm import LLMEnricher

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

TAGGABLE_MODELS = [Attraction, Stay, Restaurant, Experience, Viewpoint, WildlifePark, Event]
COMMIT_EVERY = 25


async def main() -> None:
    enricher = LLMEnricher()

    async with async_session_maker() as session:
        valid_tags = [t for (t,) in (await session.execute(select(TagVocab.tag))).all()]
        if not valid_tags:
            logger.error("tag_vocab is empty - run ingestion.enrich.seed_tag_vocab first.")
            return

        already_tagged: dict[str, set[str]] = {}
        for row in (await session.execute(select(TasteTag.entity_table, TasteTag.entity_id))).all():
            already_tagged.setdefault(row[0], set()).add(row[1])

        total_done = 0
        total_failed = 0
        total_candidates = 0

        for model in TAGGABLE_MODELS:
            table_name = model.__tablename__
            done_ids = already_tagged.get(table_name, set())
            rows = (await session.execute(
                select(model).where(
                    model.description.is_not(None), model.description != ""
                )
            )).scalars().all()
            candidates = [r for r in rows if r.id not in done_ids]
            total_candidates += len(candidates)
            logger.info(f"{table_name}: {len(rows) - len(candidates)} already tagged, "
                        f"{len(candidates)} to process.")

            since_commit = 0
            for i, entity in enumerate(candidates, start=1):
                text = entity.description or entity.name
                tags = await enricher.extract_tastes(text, valid_tags, tier=ModelTier.GROQ_8B)
                if not tags:
                    total_failed += 1
                else:
                    for tag in tags:
                        session.add(TasteTag(entity_table=table_name, entity_id=entity.id, tag=tag, weight=1.0))
                    total_done += 1

                since_commit += 1
                if since_commit >= COMMIT_EVERY:
                    await session.commit()
                    since_commit = 0

                if i % 100 == 0:
                    logger.info(f"{table_name}: {i}/{len(candidates)} processed "
                                f"({total_done} tagged, {total_failed} empty so far overall).")

            await session.commit()

        logger.info(f"Done. {total_candidates} candidates, {total_done} tagged, "
                     f"{total_failed} returned no tags.")


if __name__ == "__main__":
    asyncio.run(main())

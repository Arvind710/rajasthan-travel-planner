"""
Phase 2 §4.4(b) story-capsule writer: turns raw archive_gutenberg substrate
paragraphs (kind='history_substrate', dumped verbatim from Tod's Annals) into
attributed, retold <=200-word capsules via Groq, per the actual spec (not a
verbatim dump).

Idempotent/resumable by construction: only rows still tagged
'history_substrate' are candidates, and each row is flipped to
'retold_capsule' as soon as it's rewritten and committed, so a re-run just
picks up wherever it left off. Rows this run doesn't select are left alone
(still 'history_substrate') rather than deleted - cleaning those up, if
wanted, is a separate explicit decision, not something this script does.

The original run capped enrichment per-city (65 of 547 rows) to conserve LLM
budget under uncertainty about daily limits. GROQ_8B's free-tier budget (14K
requests/day, see app/llm/config.py) comfortably covers the full remaining
backlog, so this now processes every 'history_substrate' row with no cap -
leaving hundreds of rows as raw, un-retold, un-queryable dumps was the actual
bottleneck, not a budget constraint.

STATUS as of 2026-07-16: cap removed but this has NOT been re-run since - 482
of 547 rows are still raw 'history_substrate' (see PROGRESS.md's "KB
Data-Completeness Audit & Taste-Tag Backfill" entry). Running it via Groq is
one option; per that entry's linked master-plan rule, a one-off task this
size may instead warrant the driving assistant writing capsules directly -
whoever resumes this should decide explicitly, not just run this script by
default.
"""
import asyncio
import logging

from sqlalchemy import select

from app.db.models import Story
from app.db.session import async_session_maker
from ingestion.core.llm import LLMEnricher

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def main():
    enricher = LLMEnricher()

    async with async_session_maker() as session:
        result = await session.execute(
            select(Story).where(Story.kind == "history_substrate")
        )
        selected = result.scalars().all()

        logger.info(f"{len(selected)} raw substrate rows found; enriching all of them.")

        done = 0
        failed = 0
        for row in selected:
            try:
                capsule = await enricher.write_story_capsule(row.description, row.city_id.title())
                row.name = capsule.title[:200]
                row.description = capsule.capsule
                row.kind = "retold_capsule"
                row.entity_ref_table = "cities"
                row.entity_ref_id = row.city_id
                row.tell_when = capsule.tell_when
                row.embedding = None
                row.embedding_version = None
                session.add(row)
                await session.commit()
                done += 1
                logger.info(f"[{done}/{len(selected)}] {row.name}")
            except Exception as e:
                failed += 1
                logger.warning(f"Failed to enrich story {row.id}: {e}")

        logger.info(f"Enriched {done} capsules, {failed} failures.")


if __name__ == "__main__":
    asyncio.run(main())

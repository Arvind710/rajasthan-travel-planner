from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dal.scoring import Dials, Scored, hybrid_rank
from app.db.models import TasteTag


def rank(candidates: list[dict], query_embedding: list[float] | None, taste_vector: dict[str, float], dials: Dials | None = None) -> list[Scored]:
    """
    Ranks candidates using deterministic scoring logic.
    """
    if dials is None:
        dials = Dials()
    return hybrid_rank(candidates, query_embedding, taste_vector, dials)


async def tags_for(
    session: AsyncSession, entity_table: str, entity_ids: list[str]
) -> dict[str, dict[str, float]]:
    """Weighted taste tags for a batch of entities in one table, keyed by
    entity_id -> {tag: weight}. Entities with no taste_tags rows simply get
    an empty dict (taste_score() treats that as neutral, never an error)."""
    if not entity_ids:
        return {}
    # INV-4: ordered explicitly -- summation order in taste_score() otherwise
    # depends on unordered-SELECT row order, and floating-point addition
    # isn't strictly associative, so an unordered read can flip a near-tie
    # score a few ULPs run to run.
    stmt = (
        select(TasteTag)
        .where(TasteTag.entity_table == entity_table, TasteTag.entity_id.in_(entity_ids))
        .order_by(TasteTag.entity_id, TasteTag.tag)
    )
    result = await session.execute(stmt)
    out: dict[str, dict[str, float]] = {eid: {} for eid in entity_ids}
    for row in result.scalars().all():
        out.setdefault(row.entity_id, {})[row.tag] = row.weight
    return out

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dal.embeddings import embed_batch
from app.db.models import Base


class MixedEmbeddingVersions(Exception):
    pass


def _model_for(entity_type: str):  # type: ignore[no-untyped-def]
    for mapper in Base.registry.mappers:
        if mapper.class_.__tablename__ == entity_type:
            return mapper.class_
    raise ValueError(f"Unknown entity type: {entity_type}")


async def embeddings_for(session: AsyncSession, entity_type: str, ids: list[str]) -> dict[str, list[float]]:
    """Load stored embeddings for the given ids of one entity table, keyed by
    id. Rows without an embedding are simply absent -- so a partially-embedded
    KB degrades to taste-only ranking for the unembedded rows (hybrid_rank's
    per-candidate `v_score` guard handles the gap), never an error."""
    if not ids:
        return {}
    model_class = _model_for(entity_type)
    stmt = select(model_class.id, model_class.embedding).where(
        model_class.id.in_(ids), model_class.embedding.is_not(None)
    )
    result = await session.execute(stmt)
    return {row[0]: list(row[1]) for row in result.all()}


async def similar(session: AsyncSession, text_query: str, entity_type: str, k: int = 5) -> list[dict]:
    """
    Hybrid retrieval: SQL filter + pgvector similarity.
    """
    # 1. Embed the query
    query_emb = embed_batch([text_query])[0]

    # 2. Find the model class
    model_class = _model_for(entity_type)

    # 3. Vector search
    # Using L2 distance or cosine distance. cosine distance is usually vector.cosine_distance
    stmt = select(model_class).where(
        model_class.quarantined == False,  # noqa: E712
        model_class.defunct == False,  # noqa: E712
    ).order_by(
        model_class.embedding.cosine_distance(query_emb)
    ).limit(k)

    result = await session.execute(stmt)
    records = result.scalars().all()

    # Check for mixed embedding versions
    if records:
        versions = {getattr(r, 'embedding_version', None) for r in records}
        if len(versions) > 1:
            raise MixedEmbeddingVersions(f"Found mixed embedding versions in results: {versions}")

    # Return as dicts for taste ranking or further processing
    out = []
    for r in records:
        # Build candidate dict
        cand = {
            'id': r.id,
            'entity': r,
            'embedding': r.embedding,
            'base_quality': r.confidence or 0.5
        }
        out.append(cand)

    return out

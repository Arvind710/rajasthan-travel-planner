from datetime import datetime, timezone

import pytest

from app.dal.retrieve import MixedEmbeddingVersions, similar
from app.db.models import Attraction


@pytest.mark.phase2
@pytest.mark.ec("EC-E-06")
@pytest.mark.asyncio
async def test_ev_p2_06_mixed_embeddings(test_engine, db_session, monkeypatch):
    from sqlalchemy import delete
    await db_session.execute(delete(Attraction))

    # Setup test data with different embedding versions
    emb = [0.1] * 384

    a1 = Attraction(
        name="Fort A", slug="fort-a", source_url="a",
        fetched_at=datetime.now(timezone.utc),
        kind="monument", embedding=emb, embedding_version=1
    )
    a2 = Attraction(
        name="Fort B", slug="fort-b", source_url="b",
        fetched_at=datetime.now(timezone.utc),
        kind="monument", embedding=emb, embedding_version=2
    )
    db_session.add_all([a1, a2])
    await db_session.commit()

    # Mock embed_batch so we don't need real embeddings
    import app.dal.retrieve
    monkeypatch.setattr(app.dal.retrieve, "embed_batch", lambda texts: [[0.1] * 384])

    # Similarity search should raise MixedEmbeddingVersions
    with pytest.raises(MixedEmbeddingVersions):
        await similar(db_session, "fort", "attractions", k=5)

    # Re-embed: set them all to 2
    a1.embedding_version = 2
    db_session.add(a1)
    await db_session.commit()

    # Search should now work
    res = await similar(db_session, "fort", "attractions", k=5)
    assert len(res) == 2

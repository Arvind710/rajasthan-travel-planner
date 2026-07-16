from datetime import datetime, timezone

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.dal.discover import query
from app.dal.embeddings import embed_batch
from app.db.models import Attraction, Stay


@pytest.mark.phase2
@pytest.mark.ec("EC-E-11")
@pytest.mark.asyncio
async def test_ev_p2_10_query_bank_domain_assertions(kb_snapshot: AsyncSession):
    # Plant a "haunted fort" attraction and a "Bhangarh Resort" hotel
    attraction = Attraction(
        id="attr-haunted-fort",
        name="Bhangarh Fort",
        slug="bhangarh-fort",
        city_id="city-jaipur",
        kind="monument",
        description="A real haunted fort.",
        source_url="http://test/attr",
        fetched_at=datetime.now(timezone.utc),
        embedding=embed_batch(["A real haunted fort."])[0],
        confidence=0.9
    )

    hotel = Stay(
        id="stay-bhangarh-resort",
        name="Bhangarh Resort",
        slug="bhangarh-resort",
        city_id="city-jaipur",
        description="A haunted fort themed hotel.",
        source_url="http://test/stay",
        fetched_at=datetime.now(timezone.utc),
        embedding=embed_batch(["A haunted fort themed hotel."])[0],
        confidence=0.9
    )

    kb_snapshot.add(attraction)
    kb_snapshot.add(hotel)
    await kb_snapshot.flush()

    # Query for "haunted fort", restricted to attractions domain (D15/D7 entities)
    # The runner/discover logic should ensure that if the intent is "fort", it queries attractions.
    # We simulate this by passing domains=["attractions"]
    results = await query(kb_snapshot, "haunted fort", city="city-jaipur", domains=["attractions"])

    # Assert that the attraction is present
    assert any(r.id == "attr-haunted-fort" for r in results), "Haunted fort attraction should be returned"

    # Assert that the hotel is NEVER returned
    assert not any(r.id == "stay-bhangarh-resort" for r in results), "Bhangarh Resort planted hotel must not be returned for haunted fort query"

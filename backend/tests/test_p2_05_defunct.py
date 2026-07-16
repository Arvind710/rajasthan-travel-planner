from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.db.models import Attraction
from ingestion.core.loader import Loader
from ingestion.core.source import NormalizedRecord


@pytest.mark.asyncio
async def test_ev_p2_05_defunct(kb_snapshot):
    db_session = kb_snapshot
    source_name = "defunct_source"

    # Run N: Load 4 entities
    records_run_n = [
        NormalizedRecord(
            table_name="attractions",
            data={
                "name": "Alpha123",
                "source_url": "http://defunct_source/a",
                "fetched_at": datetime.now(timezone.utc),
                "kind": "monument",
                "city_id": "city-udaipur"
            }
        ),
        NormalizedRecord(
            table_name="attractions",
            data={
                "name": "Beta456",
                "source_url": "http://defunct_source/b",
                "fetched_at": datetime.now(timezone.utc),
                "kind": "monument",
                "city_id": "city-udaipur"
            }
        ),
        NormalizedRecord(
            table_name="attractions",
            data={
                "name": "Gamma789",
                "source_url": "http://defunct_source/c",
                "fetched_at": datetime.now(timezone.utc),
                "kind": "monument",
                "city_id": "city-udaipur"
            }
        ),
        NormalizedRecord(
            table_name="attractions",
            data={
                "name": "Delta012",
                "source_url": "http://defunct_source/d",
                "fetched_at": datetime.now(timezone.utc),
                "kind": "monument",
                "city_id": "city-udaipur"
            }
        )
    ]

    loader_n = Loader(db_session, source_name)
    await loader_n.load(records_run_n)
    res = await db_session.execute(select(Attraction).where(Attraction.source_url.like(f"%{source_name}%")))
    entities = res.scalars().all()
    assert loader_n.failures == 0, f"Loader failed with {loader_n.failures} failures"
    assert len(entities) == 4
    assert not any(e.defunct for e in entities)

    # Run N+1: Load only 3 entities (dropping Beta456)
    records_run_n_plus_1 = [
        NormalizedRecord(
            table_name="attractions",
            data={
                "name": "Alpha123",
                "source_url": "http://defunct_source/a",
                "fetched_at": datetime.now(timezone.utc),
                "kind": "monument",
                "city_id": "city-udaipur"
            }
        ),
        NormalizedRecord(
            table_name="attractions",
            data={
                "name": "Gamma789",
                "source_url": "http://defunct_source/c",
                "fetched_at": datetime.now(timezone.utc),
                "kind": "monument",
                "city_id": "city-udaipur"
            }
        ),
        NormalizedRecord(
            table_name="attractions",
            data={
                "name": "Delta012",
                "source_url": "http://defunct_source/d",
                "fetched_at": datetime.now(timezone.utc),
                "kind": "monument",
                "city_id": "city-udaipur"
            }
        )
    ]

    loader_n1 = Loader(db_session, source_name)
    await loader_n1.load(records_run_n_plus_1)

    # Row count should be stable, but Beta456 should be defunct
    res = await db_session.execute(select(Attraction).where(Attraction.source_url.like(f"%{source_name}%")))
    entities = res.scalars().all()

    assert len(entities) == 4

    names = [e.name for e in entities]
    print(f"Entities found: {names}")

    a = next((e for e in entities if "Alpha123" in e.name), None)
    b = next((e for e in entities if "Beta456" in e.name), None)

    assert a is not None, f"A not found in {names}"
    assert b is not None, f"B not found in {names}"

    assert a.defunct is False
    assert b.defunct is True

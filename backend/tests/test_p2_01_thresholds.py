from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.db.models import IngestionLog, Stay
from ingestion.core.loader import Loader
from ingestion.core.source import NormalizedRecord


@pytest.mark.phase2
@pytest.mark.ec("EC-E-01")
@pytest.mark.asyncio
async def test_ev_p2_01_threshold_abort(test_engine, db_session):
    # Setup 50 rows and an initial log
    source_name = "test_source"
    for i in range(50):
        stay = Stay(
            name=f"Hotel {i}",
            slug=f"hotel-{i}",
            source_url=f"http://test.com/{i}",
            fetched_at=datetime.now(timezone.utc)
        )
        db_session.add(stay)

    log = IngestionLog(source=source_name, records_added=50)
    db_session.add(log)
    await db_session.commit()

    loader = Loader(db_session, source_name)

    # 0 records -> should abort (100% drop)
    with pytest.raises(ValueError, match="> 30%"):
        await loader.load([])

    # Check that alarm log was created
    res = await db_session.execute(select(IngestionLog).where(IngestionLog.message.like("%ALARM%")).order_by(IngestionLog.id.desc()))
    alarm = res.scalars().first()
    assert alarm is not None

    # 40 records -> should apply normally (20% drop)
    records = []
    for i in range(40):
        records.append(NormalizedRecord(
            table_name="stays",
            data={
                "name": f"Hotel {i}",
                "source_url": f"http://test.com/{i}",
                "fetched_at": datetime.now(timezone.utc),
                "city_id": "udaipur"
            }
        ))

    await loader.load(records) # Should not raise

    # 25 records on top of 40 records (37.5% drop) -> should abort
    with pytest.raises(ValueError, match="> 30%"):
        await loader.load(records[:25])

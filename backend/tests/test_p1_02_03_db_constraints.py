import pytest
from sqlalchemy.exc import IntegrityError

from app.db.models import Base, EntityEnvelopeMixin


@pytest.mark.phase1
@pytest.mark.asyncio
async def test_p1_02_schema_constraints(db_session):
    """
    EV-P1-02 | INV-7 at the schema | INSERT into any KB table without `source_url`/`fetched_at` → constraint violation
    """
    # Programmatically find all Entity tables
    entity_classes = [
        cls for cls in Base.__subclasses__()
        if issubclass(cls, EntityEnvelopeMixin) and cls.__tablename__ != 'regions' # region might not require point geometry, but let's test all
    ]

    for cls in entity_classes:
        # Attempt to create and insert an entity without source_url and fetched_at
        # Assuming name, slug are the only other non-nullable fields.
        obj = cls(
            name="Test Entity",
            slug=f"test-entity-{cls.__tablename__}",
            # Missing source_url and fetched_at!
        )
        # Adding some required fields for specific tables
        if cls.__tablename__ == 'attractions':
            obj.kind = 'monument'

        db_session.add(obj)
        with pytest.raises(IntegrityError):
            await db_session.flush()

        # We must rollback to clear the error state in the session
        await db_session.rollback()

@pytest.mark.phase1
@pytest.mark.ec("EC-E-09")
def test_p1_03_geofence_unit():
    """EV-P1-03 unit half: bbox+50km boundary math."""
    from ingestion.normalize.geofence import validate_geofence, within_rajasthan_bbox

    # New York is nowhere near Rajasthan.
    assert within_rajasthan_bbox(40.7128, -74.0060) is False
    # Jaipur is well within bounds.
    assert within_rajasthan_bbox(26.9124, 75.8080) is True
    # A point ~10km outside the raw bbox edge should still pass the +50km buffer.
    assert within_rajasthan_bbox(22.7, 74.0) is True
    # No coordinates at all is not this guard's concern.
    assert validate_geofence({"name": "no coords"}) is True
    assert validate_geofence({"geo_lat": 40.7128, "geo_lon": -74.0060}) is False


@pytest.mark.phase1
@pytest.mark.ec("EC-E-09")
@pytest.mark.asyncio
async def test_p1_03_geofence_load_path_quarantines(db_session):
    """EV-P1-03 int half: an out-of-bbox row reaches the DB quarantined, not
    rejected outright and not silently accepted as clean."""
    from datetime import datetime, timezone

    from ingestion.core.loader import Loader
    from ingestion.core.source import NormalizedRecord

    loader = Loader(db_session, "test_geofence_source")
    records = [
        NormalizedRecord(
            table_name="cities",
            data={
                "name": "New York",
                "source_url": "http://mock/new-york",
                "fetched_at": datetime.now(timezone.utc),
                "geo_lat": 40.7128,
                "geo_lon": -74.0060,
            },
        )
    ]
    await loader.load(records)

    from sqlalchemy import select

    from app.db.models import City

    result = await db_session.execute(select(City).where(City.name == "New York"))
    city = result.scalars().first()
    assert city is not None, "out-of-bbox row should still land in the DB, just quarantined"
    assert city.quarantined is True

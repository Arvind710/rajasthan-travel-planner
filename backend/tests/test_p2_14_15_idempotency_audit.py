from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.db.models import Attraction, City, OffbeatSite, RoadMatrix, Viewpoint
from ingestion.core.loader import Loader
from ingestion.core.source import NormalizedRecord
from ingestion.enrich.kb_audit import SEED_CITIES, run_kb_audit


@pytest.mark.phase2
@pytest.mark.inv("INV-4")
@pytest.mark.asyncio
async def test_ev_p2_14_idempotency(db_session):
    """Running the loader twice from the same records must not duplicate
    rows -- upsert, not insert-insert."""
    loader = Loader(db_session, "idempotency_source")
    records = [
        NormalizedRecord(
            table_name="attractions",
            data={
                "name": "Idempotency Test Fort",
                "source_url": "http://test/idempotent-fort",
                "fetched_at": datetime.now(timezone.utc),
                "kind": "fort",
                "city_id": "city-test",
            },
        )
    ]

    await loader.load(records)
    result = await db_session.execute(
        select(Attraction).where(Attraction.name == "Idempotency Test Fort")
    )
    first_pass_count = len(result.scalars().all())
    assert first_pass_count == 1

    # Re-run with the identical record set (as a re-ingestion of the same
    # source would produce).
    await loader.load(records)
    result = await db_session.execute(
        select(Attraction).where(Attraction.name == "Idempotency Test Fort")
    )
    second_pass_count = len(result.scalars().all())
    assert second_pass_count == 1, "re-running the loader must not duplicate rows"


@pytest.mark.phase2
@pytest.mark.ec("EC-J-03")
@pytest.mark.ec("EC-J-07")
@pytest.mark.ec("EC-J-11")
@pytest.mark.ec("EC-J-13")
@pytest.mark.ec("EC-C-14")
@pytest.mark.asyncio
async def test_ev_p2_15_data_audit_clean_when_correctly_populated(db_session):
    """A correctly-populated KB (representative rows matching each named
    entity's real-world accessibility/access-rule/drone/species facts) must
    pass the audit clean."""
    db_session.add_all(
        [
            Attraction(
                name="Mehrangarh Fort", slug="mehrangarh-fort", city_id="city-jodhpur",
                kind="fort", kind_data={"lift": True},
                source_url="http://mock", fetched_at=datetime(2026, 7, 15, tzinfo=timezone.utc),
            ),
            Attraction(
                name="Amber Fort - Upper Palace", slug="amber-fort-upper", city_id="city-jaipur",
                kind="fort", kind_data={"wheelchair": False},
                source_url="http://mock", fetched_at=datetime(2026, 7, 15, tzinfo=timezone.utc),
            ),
            Attraction(
                name="Khichan Demoiselle Crane Site", slug="khichan-cranes", city_id="city-jaisalmer",
                kind="wildlife", kind_data={"species_window": "Sep-Mar"},
                source_url="http://mock", fetched_at=datetime(2026, 7, 15, tzinfo=timezone.utc),
            ),
            OffbeatSite(
                name="Tanot Mata Temple", slug="tanot-mata-temple", city_id="city-jaisalmer",
                access_rules="ID required; confirm timings locally near the border",
                permit_required=True,
                source_url="http://mock", fetched_at=datetime(2026, 7, 15, tzinfo=timezone.utc),
            ),
            OffbeatSite(
                name="Longewala War Memorial", slug="longewala-war-memorial", city_id="city-jaisalmer",
                access_rules="Border-zone; verify locally before visiting",
                source_url="http://mock", fetched_at=datetime(2026, 7, 15, tzinfo=timezone.utc),
            ),
            Viewpoint(
                name="Longewala Border Viewpoint", slug="longewala-viewpoint", city_id="city-jaisalmer",
                drone_allowed=False,
                source_url="http://mock", fetched_at=datetime(2026, 7, 15, tzinfo=timezone.utc),
            ),
        ]
    )
    for slug in SEED_CITIES:
        db_session.add(City(
            id=f"city-{slug}", name=slug.title(), slug=slug,
            source_url="http://mock", fetched_at=datetime(2026, 7, 15, tzinfo=timezone.utc),
        ))
    for i, a in enumerate(SEED_CITIES):
        for b in SEED_CITIES[i + 1:]:
            db_session.add(RoadMatrix(origin_city_id=a, destination_city_id=b, road_hours=3.0))

    await db_session.flush()

    report = await run_kb_audit(db_session)
    assert report.clean, report.issues


@pytest.mark.phase2
@pytest.mark.asyncio
async def test_ev_p2_15_data_audit_catches_a_real_gap(db_session):
    """The audit isn't vacuous: a missing road_matrix pair must actually be
    reported, not silently pass."""
    for slug in SEED_CITIES:
        db_session.add(City(
            id=f"city-{slug}", name=slug.title(), slug=slug,
            source_url="http://mock", fetched_at=datetime(2026, 7, 15, tzinfo=timezone.utc),
        ))
    # Only one road_matrix pair instead of the full set -- the rest are gaps.
    db_session.add(RoadMatrix(origin_city_id="jaipur", destination_city_id="udaipur", road_hours=6.0))
    await db_session.flush()

    report = await run_kb_audit(db_session)
    assert not report.clean
    assert any("road_matrix missing pairs" in issue for issue in report.issues)
    assert any("Mehrangarh" in issue for issue in report.issues)

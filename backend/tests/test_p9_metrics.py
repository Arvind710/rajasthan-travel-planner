"""Phase 9 §4.2 / EV-P9-05: problem-statement §12 success-metrics
instrumentation. Every product event type fires and lands in
`product_events`, `POST /events` accepts the two client-fireable ones and
rejects the rest, and the admin §12 panel (`app.admin.queries.
product_metrics_summary`) computes correct values from a hand-seeded,
hand-computed-expected set of events -- not just "the query runs".
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import pytest_asyncio

import app.db.session as db_session_module
from app.admin import queries as admin_queries
from app.db.models import Feedback, PlanRecord, ProductEvent, Trip
from app.main import app
from app.metrics import EVENT_NAMES, record_event
from app.orchestrator import bus as bus_module
from app.rate_limit import limiter


@pytest_asyncio.fixture
async def http_client(async_session_maker, monkeypatch) -> AsyncGenerator[httpx.AsyncClient, None]:
    monkeypatch.setattr(db_session_module, "async_session_maker", async_session_maker)
    bus_module._default_bus = None
    limiter.reset()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    bus_module._default_bus = None


@pytest.mark.phase9
@pytest.mark.asyncio
async def test_p9_every_product_event_name_fires(db_session, async_session_maker):
    """EV-P9-05: all 10 `product_events` names + the pre-existing
    `Feedback` table (section_thumbs) round-trip -- 11 of the phase's "12
    event types"; the 12th ("revision_count per plan") is a derived metric
    computed FROM `regeneration_requested` rows, not its own stored event
    (see app/db/models.py's `ProductEvent` docstring for why)."""
    async with async_session_maker() as session:
        session.add(Trip(id="t-events"))
        await session.commit()

    for name in sorted(EVENT_NAMES):
        await record_event(async_session_maker, name, trip_id="t-events", properties={"probe": name})

    async with async_session_maker() as session:
        session.add(Feedback(trip_id="t-events", section="itinerary", rating="up"))
        await session.commit()

    async with async_session_maker() as session:
        from sqlalchemy import select

        rows = (await session.execute(select(ProductEvent).where(ProductEvent.trip_id == "t-events"))).scalars().all()
        fired_names = {r.name for r in rows}
        feedback_rows = (await session.execute(select(Feedback).where(Feedback.trip_id == "t-events"))).scalars().all()

    assert fired_names == EVENT_NAMES, f"missing event types: {EVENT_NAMES - fired_names}"
    assert len(feedback_rows) == 1


@pytest.mark.phase9
@pytest.mark.asyncio
async def test_p9_record_event_rejects_unknown_name(db_session, async_session_maker):
    with pytest.raises(ValueError):
        await record_event(async_session_maker, "not_a_real_event", trip_id="t-x")


@pytest.mark.phase9
@pytest.mark.asyncio
async def test_p9_post_events_accepts_client_fireable_and_rejects_others(db_session, http_client, async_session_maker):
    async with async_session_maker() as session:
        session.add(Trip(id="t-link"))
        await session.commit()

    ok = await http_client.post(
        "/api/v1/events",
        json={"name": "link_clicked", "trip_id": "t-link", "properties": {"link_type": "booking"}},
    )
    assert ok.status_code == 204

    ok2 = await http_client.post("/api/v1/events", json={"name": "felt_personal_survey", "properties": {"score": 5}})
    assert ok2.status_code == 204

    # Server-originated-only events must NOT be forgeable by a client.
    forged = await http_client.post("/api/v1/events", json={"name": "plan_generated", "trip_id": "t-link"})
    assert forged.status_code == 400

    unknown = await http_client.post("/api/v1/events", json={"name": "made_up_event"})
    assert unknown.status_code == 400

    from sqlalchemy import select

    async with async_session_maker() as session:
        rows = (await session.execute(select(ProductEvent).where(ProductEvent.trip_id == "t-link"))).scalars().all()
    assert len(rows) == 1
    assert rows[0].name == "link_clicked"
    assert rows[0].properties["link_type"] == "booking"


@pytest.mark.phase9
@pytest.mark.asyncio
async def test_p9_admin_panel_computes_section12_metrics_from_seeded_events(db_session, async_session_maker):
    """Hand-seeded, hand-computed-expected: 4 generated plans, one fully
    clean (saved, no revisions), one revised twice then saved (still counts
    as accepted, <= major-regeneration threshold), one revised 3x and never
    saved (not accepted), one abandoned at CLARIFY (never generated)."""
    async with async_session_maker() as session:
        for tid in ("g1", "g2", "g3", "abandoned"):
            session.add(Trip(id=tid))
        await session.commit()

    # g1: clean accept.
    await record_event(async_session_maker, "plan_generated", trip_id="g1")
    await record_event(async_session_maker, "plan_saved", trip_id="g1")

    # g2: 2 revisions (<= threshold of 2), then exported -- still accepted.
    await record_event(async_session_maker, "plan_generated", trip_id="g2")
    await record_event(async_session_maker, "regeneration_requested", trip_id="g2")
    await record_event(async_session_maker, "regeneration_requested", trip_id="g2")
    await record_event(async_session_maker, "plan_exported", trip_id="g2", properties={"format": "pdf"})

    # g3: 3 revisions (over threshold), never saved/exported -- not accepted.
    await record_event(async_session_maker, "plan_generated", trip_id="g3")
    for _ in range(3):
        await record_event(async_session_maker, "regeneration_requested", trip_id="g3")

    # abandoned: shown questions, never answered, never generated.
    await record_event(async_session_maker, "clarify_questions_shown", trip_id="abandoned")
    await record_event(async_session_maker, "clarify_questions_abandoned", trip_id="abandoned")

    # g1 and g2 also show a clarify round that WAS answered.
    await record_event(async_session_maker, "clarify_questions_shown", trip_id="g1")
    await record_event(async_session_maker, "clarify_questions_answered", trip_id="g1")
    await record_event(async_session_maker, "clarify_questions_shown", trip_id="g2")
    await record_event(async_session_maker, "clarify_questions_answered", trip_id="g2")

    # Link clicks: 2 booking, 1 map, spread across the 3 generated plans.
    await record_event(async_session_maker, "link_clicked", trip_id="g1", properties={"link_type": "booking"})
    await record_event(async_session_maker, "link_clicked", trip_id="g2", properties={"link_type": "booking"})
    await record_event(async_session_maker, "link_clicked", trip_id="g3", properties={"link_type": "map"})

    # Felt-personal: two responses, scores 4 and 5.
    await record_event(async_session_maker, "felt_personal_survey", trip_id="g1", properties={"score": 4})
    await record_event(async_session_maker, "felt_personal_survey", trip_id="g2", properties={"score": 5})

    # Return visit + owners: one owner with 2 trips.
    await record_event(async_session_maker, "return_visit", trip_id="g2", owner_id="owner-1")

    async with async_session_maker() as session:
        session.add(Feedback(trip_id="g1", section="ledger", rating="down", comment="price was wrong"))
        session.add(Feedback(trip_id="g2", section="itinerary", rating="up"))
        await session.commit()

    result = await admin_queries.product_metrics_summary(async_session_maker)

    assert result["plan_generated_count"] == 3
    # accepted: g1 (0 revisions, saved) + g2 (2 revisions, exported) = 2/3.
    assert result["acceptance_rate"] == pytest.approx(2 / 3)
    # edit depths across generated plans: g1=0, g2=2, g3=3 -> median 2.
    assert result["edit_depth_median"] == 2
    assert result["clarify_questions_shown"] == 3
    assert result["clarify_questions_answered"] == 2
    assert result["clarify_efficiency"] == pytest.approx(2 / 3)
    # 1 abandoned out of 3 distinct trips that ever showed a question.
    assert result["clarify_abandonment_rate"] == pytest.approx(1 / 3)
    assert result["booking_ctr_per_plan"] == pytest.approx(3 / 3)  # 3 total clicks / 3 generated plans
    assert result["defect_reports"] == 1
    assert result["defect_rate_per_100_plans"] == pytest.approx(1 / 3 * 100)
    assert result["felt_personal_score"] == pytest.approx((4 + 5) / 2)
    assert result["felt_personal_responses"] == 2
    assert result["return_rate"] == pytest.approx(1 / 1)  # 1 return visit / 1 distinct owner
    assert result["return_visits"] == 1
    assert result["distinct_owners"] == 1
    by_type = {r["link_type"]: r["n"] for r in result["link_clicks_by_type"]}
    assert by_type == {"booking": 2, "map": 1}


@pytest.mark.phase9
@pytest.mark.asyncio
async def test_p9_clarify_abandonment_nightly_job_marks_stale_trips_once(db_session, async_session_maker):
    from app.jobs.nightly import mark_abandoned_clarify_trips

    stale_checkpoint_at = (datetime.now(timezone.utc) - timedelta(hours=5)).isoformat()
    fresh_checkpoint_at = datetime.now(timezone.utc).isoformat()

    async with async_session_maker() as session:
        session.add(Trip(id="stale-clarify"))
        session.add(Trip(id="fresh-clarify"))
        await session.commit()

    async with async_session_maker() as session:
        session.add(
            PlanRecord(
                trip_id="stale-clarify", version=0, document={},
                blackboard_checkpoint={"state": "CLARIFY", "checkpoint_at": stale_checkpoint_at, "clarify_round": 1},
            )
        )
        session.add(
            PlanRecord(
                trip_id="fresh-clarify", version=0, document={},
                blackboard_checkpoint={"state": "CLARIFY", "checkpoint_at": fresh_checkpoint_at, "clarify_round": 1},
            )
        )
        await session.commit()

    marked_first = await mark_abandoned_clarify_trips(async_session_maker)
    assert marked_first == 1

    from sqlalchemy import select

    async with async_session_maker() as session:
        rows = (
            await session.execute(select(ProductEvent).where(ProductEvent.name == "clarify_questions_abandoned"))
        ).scalars().all()
    assert {r.trip_id for r in rows} == {"stale-clarify"}

    # Re-running the job must not double-count the same trip.
    marked_second = await mark_abandoned_clarify_trips(async_session_maker)
    assert marked_second == 0

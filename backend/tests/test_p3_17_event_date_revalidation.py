"""EV-P3-16 / EC-B-03: user abandons at the CLARIFY question step and returns
days later. CLARIFY is a checkpointed wait-state, so the session must resume
exactly there -- and since date-dependent inferences may now be stale, the
revalidation hook should fire and flag the travel_dates slot for reconfirmation.
A quick return (no meaningful gap) must NOT trigger it.
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.db.models import Trip
from app.models.traveller import Provenance, Slot, TravellerProfile
from app.orchestrator.blackboard import Blackboard
from app.orchestrator.bus import EventBus
from app.orchestrator.revalidation import revalidate_on_resume


async def _new_trip(async_session_maker, prefix: str) -> str:
    trip_id = f"{prefix}-{uuid.uuid4().hex[:8]}"
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()
    return trip_id


def _bb_with_explicit_dates(trip_id: str, checkpoint_age: timedelta) -> Blackboard:
    profile = TravellerProfile()
    profile.fundamentals.travel_dates = Slot(value="10-15 Dec", status=Provenance.explicit)
    bb = Blackboard(trip_id=trip_id, state="CLARIFY", profile=profile)
    bb.checkpoint_at = datetime.now(timezone.utc) - checkpoint_age
    return bb


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-B-03")
async def test_p3_17_stale_clarify_checkpoint_revalidates_dates_and_notifies(async_session_maker):
    trip_id = await _new_trip(async_session_maker, "trip-stale-clarify")
    bb = _bb_with_explicit_dates(trip_id, timedelta(days=3))
    bus = EventBus(async_session_maker)

    fired = await revalidate_on_resume(bb, bus)

    assert fired is True
    # The stale explicit date is reset so the (future) intake/clarify logic
    # re-confirms it instead of silently trusting a 3-day-old answer.
    assert bb.profile.fundamentals.travel_dates.status == Provenance.unknown
    assert bb.profile.fundamentals.travel_dates.value is None

    history = await bus.history_since(bb.trip_id, 0)
    notices = [payload for _eid, payload in history if payload["type"] == "notice"]
    assert len(notices) == 1
    assert notices[0]["code"] == "DATES_REVALIDATION"
    assert "reconfirm" in notices[0]["message"].lower()


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-B-03")
async def test_p3_17_quick_return_does_not_trigger_revalidation(async_session_maker):
    trip_id = await _new_trip(async_session_maker, "trip-quick-return")
    bb = _bb_with_explicit_dates(trip_id, timedelta(minutes=5))
    bus = EventBus(async_session_maker)

    fired = await revalidate_on_resume(bb, bus)

    assert fired is False
    assert bb.profile.fundamentals.travel_dates.status == Provenance.explicit
    assert bb.profile.fundamentals.travel_dates.value == "10-15 Dec"
    assert await bus.history_since(bb.trip_id, 0) == []


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-B-03")
async def test_p3_17_no_dates_set_yet_is_a_silent_no_op(async_session_maker):
    trip_id = await _new_trip(async_session_maker, "trip-no-dates")
    bb = Blackboard(trip_id=trip_id, state="CLARIFY")
    bb.checkpoint_at = datetime.now(timezone.utc) - timedelta(days=10)
    bus = EventBus(async_session_maker)

    fired = await revalidate_on_resume(bb, bus)
    assert fired is False  # nothing explicit/inferred to revalidate


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-B-03")
async def test_p3_17_only_fires_for_clarify_state(async_session_maker):
    trip_id = await _new_trip(async_session_maker, "trip-not-clarify")
    bb = _bb_with_explicit_dates(trip_id, timedelta(days=10))
    bb.state = "SECTION_BUILD"
    bus = EventBus(async_session_maker)

    fired = await revalidate_on_resume(bb, bus)
    assert fired is False
    assert bb.profile.fundamentals.travel_dates.status == Provenance.explicit

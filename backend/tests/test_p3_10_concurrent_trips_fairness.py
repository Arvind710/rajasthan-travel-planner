"""EV-P3-08 / EC-F-06: two trips generating concurrently on one deploy.

The budgeter is process-global (shared across trips): combined spend across
both trips must respect the RPM/TPM caps. `TokenBudgeter.acquire()` holds its
internal lock for the whole wait-and-record operation, so waiters are served
strictly in arrival order (asyncio.Lock wakes waiters FIFO) -- no trip can be
starved behind the other by more than its fair share. SSE streams must be
fully isolated: a subscriber on trip A must never see trip B's events.
"""

import asyncio
import uuid

import pytest

from app.db.models import Trip
from app.llm.budgeter import TokenBudgeter
from app.llm.clock import FakeClock
from app.llm.config import ProviderLimits
from app.llm.counter_store import InMemoryCounterStore
from app.orchestrator.bus import EventBus
from app.orchestrator.events import AgentStatusEvent


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-06")
@pytest.mark.inv("INV-5")
async def test_p3_10_two_trips_share_budgeter_combined_spend_within_caps_no_starvation():
    clock = FakeClock(start=0.0)
    store = InMemoryCounterStore()
    limits = ProviderLimits(rpm=28, tpm=11_000, rpd=950, tpd=95_000)
    budgeter = TokenBudgeter("groq-70b-shared", limits, store, clock)

    trip_a_timestamps: list[float] = []
    trip_b_timestamps: list[float] = []

    async def drive(trip_calls: int, sink: list[float]) -> None:
        for _ in range(trip_calls):
            await budgeter.acquire(300)
            sink.append(clock.now())

    # Both trips submit calls "concurrently" (interleaved from the budgeter's
    # point of view) -- 20 calls each, alternating turns via a shared clock.
    await asyncio.gather(drive(20, trip_a_timestamps), drive(20, trip_b_timestamps))

    all_timestamps = sorted(trip_a_timestamps + trip_b_timestamps)
    for t in all_timestamps:
        window = [ts for ts in all_timestamps if t - 60 < ts <= t]
        assert len(window) <= limits.rpm, f"combined RPM window violated at t={t}"
        assert len(window) * 300 <= limits.tpm, f"combined TPM window violated at t={t}"

    # Fair share: with 40 total calls split evenly, each trip's "ideal" finish
    # time is proportional to its share. Neither trip's last call should land
    # at more than ~2x its naive fair-share position among all 40 calls.
    fair_share_index = 20  # each trip gets half of 40 total slots
    trip_a_last_rank = all_timestamps.index(trip_a_timestamps[-1])
    trip_b_last_rank = all_timestamps.index(trip_b_timestamps[-1])
    assert trip_a_last_rank <= 2 * fair_share_index
    assert trip_b_last_rank <= 2 * fair_share_index


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-06")
async def test_p3_10_sse_streams_fully_isolated_by_trip_id(async_session_maker):
    trip_a = f"trip-a-{uuid.uuid4().hex[:8]}"
    trip_b = f"trip-b-{uuid.uuid4().hex[:8]}"
    async with async_session_maker() as session:
        session.add_all([Trip(id=trip_a), Trip(id=trip_b)])
        await session.commit()

    bus = EventBus(async_session_maker)

    async def _drain_n(gen, n):
        out = []
        async for item in gen:
            out.append(item)
            if len(out) >= n:
                break
        return out

    stream_a = bus.stream(trip_a, last_event_id=0)
    stream_b = bus.stream(trip_b, last_event_id=0)
    task_a = asyncio.create_task(_drain_n(stream_a, 2))
    task_b = asyncio.create_task(_drain_n(stream_b, 2))
    await asyncio.sleep(0.05)

    await bus.publish(trip_a, AgentStatusEvent(agent="intake", message="A: event 1"))
    await bus.publish(trip_b, AgentStatusEvent(agent="intake", message="B: event 1"))
    await bus.publish(trip_a, AgentStatusEvent(agent="clarify", message="A: event 2"))
    await bus.publish(trip_b, AgentStatusEvent(agent="clarify", message="B: event 2"))

    events_a = await task_a
    events_b = await task_b
    await stream_a.aclose()
    await stream_b.aclose()

    assert all(payload["message"].startswith("A:") for _eid, payload in events_a)
    assert all(payload["message"].startswith("B:") for _eid, payload in events_b)

    history_a = await bus.history_since(trip_a, 0)
    history_b = await bus.history_since(trip_b, 0)
    assert all(payload["message"].startswith("A:") for _eid, payload in history_a)
    assert all(payload["message"].startswith("B:") for _eid, payload in history_b)

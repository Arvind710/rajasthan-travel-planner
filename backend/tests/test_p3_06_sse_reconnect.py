import asyncio
import uuid

import pytest

from app.db.models import Trip
from app.orchestrator.bus import EventBus
from app.orchestrator.events import AgentStatusEvent, DoneEvent


async def _drain_n(gen, n: int) -> list[tuple[int, dict | None]]:
    out = []
    async for item in gen:
        out.append(item)
        if len(out) >= n:
            break
    return out


@pytest.mark.phase3
@pytest.mark.ec("EC-F-09")
@pytest.mark.asyncio
async def test_p3_06_reconnect_with_last_event_id_replays_missed_events(async_session_maker):
    trip_id = f"sse-reconnect-{uuid.uuid4().hex[:8]}"
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()

    bus = EventBus(async_session_maker)

    # First "client" connects and sees the first two events.
    first_conn = bus.stream(trip_id, last_event_id=0)
    first_task = asyncio.create_task(_drain_n(first_conn, 2))

    await asyncio.sleep(0.05)  # let it subscribe before we publish
    id1 = await bus.publish(trip_id, AgentStatusEvent(agent="intake", message="event one"))
    id2 = await bus.publish(trip_id, AgentStatusEvent(agent="clarify", message="event two"))

    first_events = await first_task
    await first_conn.aclose()
    assert [e for e, _ in first_events] == [id1, id2]

    # Client disconnects. Two more events are published while nobody is listening.
    id3 = await bus.publish(trip_id, AgentStatusEvent(agent="route_search", message="event three"))
    id4 = await bus.publish(trip_id, DoneEvent(plan_version=1))

    # Second "client" reconnects with Last-Event-ID = id2 and must receive
    # exactly the events it missed, in order, with no duplicates.
    second_conn = bus.stream(trip_id, last_event_id=id2)
    replayed = [event async for event in second_conn]

    assert [e for e, _ in replayed] == [id3, id4]
    assert replayed[-1][1]["type"] == "done"


@pytest.mark.phase3
@pytest.mark.ec("EC-F-09")
@pytest.mark.asyncio
async def test_p3_06_client_connecting_late_with_no_last_event_id_gets_full_replay(async_session_maker):
    """EV-P3-11: "Client connects after 10 events -> full replay"."""
    trip_id = f"sse-late-{uuid.uuid4().hex[:8]}"
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()

    bus = EventBus(async_session_maker)

    # 10 events published with nobody listening at all.
    published_ids = []
    for i in range(9):
        eid = await bus.publish(trip_id, AgentStatusEvent(agent="itinerary", message=f"event {i}"))
        published_ids.append(eid)
    published_ids.append(await bus.publish(trip_id, DoneEvent(plan_version=1)))
    assert len(published_ids) == 10

    # A client connecting late with no Last-Event-ID (default 0) must see the
    # complete history from the start, not just events going forward.
    late_conn = bus.stream(trip_id, last_event_id=0)
    replayed = [event async for event in late_conn]

    assert [e for e, _ in replayed] == published_ids
    assert replayed[-1][1]["type"] == "done"


@pytest.mark.phase3
@pytest.mark.ec("EC-F-09")
@pytest.mark.inv("INV-4")
@pytest.mark.asyncio
async def test_p3_06_three_concurrent_consumers_converge_to_identical_final_state(async_session_maker):
    """EV-P3-11: "three tabs on one trip... identical final state"."""
    trip_id = f"sse-three-tabs-{uuid.uuid4().hex[:8]}"
    async with async_session_maker() as session:
        session.add(Trip(id=trip_id))
        await session.commit()

    bus = EventBus(async_session_maker)

    conn_a = bus.stream(trip_id, last_event_id=0)
    conn_b = bus.stream(trip_id, last_event_id=0)
    conn_c = bus.stream(trip_id, last_event_id=0)
    task_a = asyncio.create_task(_drain_all(conn_a))
    task_b = asyncio.create_task(_drain_all(conn_b))
    task_c = asyncio.create_task(_drain_all(conn_c))
    await asyncio.sleep(0.05)  # let all three subscribe before publishing

    await bus.publish(trip_id, AgentStatusEvent(agent="intake", message="event one"))
    await bus.publish(trip_id, AgentStatusEvent(agent="clarify", message="event two"))
    await bus.publish(trip_id, AgentStatusEvent(agent="route_search", message="event three"))
    await bus.publish(trip_id, DoneEvent(plan_version=1))

    events_a, events_b, events_c = await asyncio.gather(task_a, task_b, task_c)

    # All three tabs converge to the exact same event sequence -- no
    # crosstalk, no dropped events, no duplicates, no reordering.
    assert events_a == events_b == events_c
    assert [e for e, _ in events_a] == sorted(e for e, _ in events_a)
    assert events_a[-1][1]["type"] == "done"


async def _drain_all(gen) -> list[tuple[int, dict | None]]:
    """Drains a stream until its terminal event (done/unrecoverable error)."""
    out = []
    async for event_id, payload in gen:
        if payload is None:
            continue  # heartbeat
        out.append((event_id, payload))
        if payload["type"] == "done":
            break
    return out

import asyncio
from collections import defaultdict
from collections.abc import AsyncGenerator, Callable
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AgentTrace
from app.security.pii_scrub import scrub_event_payload

HEARTBEAT_SECONDS = 15.0


def _is_terminal(payload: dict[str, Any] | None) -> bool:
    if payload is None:
        return False
    if payload.get("type") == "done":
        return True
    return payload.get("type") == "error" and not payload.get("recoverable", True)


class EventBus:
    """Persists every event to `agent_traces` (the durable, replayable log) and
    fans it out to any live SSE subscribers for that trip."""

    def __init__(self, session_factory: Callable[[], AsyncSession]) -> None:
        self._session_factory = session_factory
        self._subscribers: dict[str, list[asyncio.Queue]] = defaultdict(list)

    async def publish(self, trip_id: str, event: BaseModel) -> int:
        # EC-I-08/INV-8: scrub free-text message fields (error/notice/
        # agent_status) before this ever reaches durable storage or a live
        # subscriber -- see app/security/pii_scrub.py for scope.
        payload = scrub_event_payload(event.model_dump(mode="json"))
        async with self._session_factory() as session:
            trace = AgentTrace(
                trip_id=trip_id,
                agent_name=payload.get("agent", payload["type"]),
                status=payload["type"],
                payload=payload,
            )
            session.add(trace)
            await session.commit()
            await session.refresh(trace)
            event_id = trace.id

        for q in list(self._subscribers.get(trip_id, [])):
            q.put_nowait((event_id, payload))
        return event_id

    async def publish_ephemeral(self, trip_id: str, payload: dict[str, Any]) -> None:
        """EC-I-07: notifies live SSE subscribers of a trip that's about to
        be cascade-deleted -- fans out only, no `agent_traces` write, since
        that row (and the trip's whole row family) is gone a moment later.
        Always closes the stream (see `stream()`'s `-2` sentinel handling)."""
        for q in list(self._subscribers.get(trip_id, [])):
            q.put_nowait((-2, payload))

    def subscribe(self, trip_id: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._subscribers[trip_id].append(q)
        return q

    def unsubscribe(self, trip_id: str, q: asyncio.Queue) -> None:
        subs = self._subscribers.get(trip_id)
        if subs and q in subs:
            subs.remove(q)

    async def history_since(self, trip_id: str, last_event_id: int) -> list[tuple[int, dict[str, Any]]]:
        async with self._session_factory() as session:
            result = await session.execute(
                select(AgentTrace)
                .where(AgentTrace.trip_id == trip_id, AgentTrace.id > last_event_id)
                .order_by(AgentTrace.id)
            )
            return [(row.id, row.payload) for row in result.scalars() if row.payload is not None]

    async def stream(
        self, trip_id: str, last_event_id: int = 0
    ) -> AsyncGenerator[tuple[int, dict[str, Any] | None], None]:
        """Yields (event_id, payload) pairs; payload is None for a heartbeat tick."""
        q = self.subscribe(trip_id)
        try:
            last_sent = last_event_id
            history = await self.history_since(trip_id, last_event_id)
            for i, (event_id, payload) in enumerate(history):
                last_sent = event_id
                yield event_id, payload
                # Close only when the terminal event is the NEWEST one -- a
                # revised trip's history contains a `done` followed by later
                # plan_delta/done events (EC-F-08/EC-H-11); returning at the
                # first terminal would silently drop everything after it on
                # reconnect.
                if _is_terminal(payload) and i == len(history) - 1:
                    return

            while True:
                try:
                    event_id, payload = await asyncio.wait_for(q.get(), timeout=HEARTBEAT_SECONDS)
                except asyncio.TimeoutError:
                    yield -1, None
                    continue
                if event_id == -2:
                    # `publish_ephemeral` sentinel -- always forwarded and
                    # always closes the stream, regardless of `last_sent`
                    # (the trip's row family is gone the instant after this).
                    yield event_id, payload
                    return
                if event_id <= last_sent:
                    continue
                last_sent = event_id
                yield event_id, payload
                if _is_terminal(payload):
                    return
        finally:
            self.unsubscribe(trip_id, q)


_default_bus: EventBus | None = None


def get_default_bus() -> EventBus:
    global _default_bus
    if _default_bus is None:
        from app.db.session import async_session_maker

        _default_bus = EventBus(async_session_maker)
    return _default_bus

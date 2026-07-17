import socket
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest

from app.llm.client import LLMGateway
from app.llm.fixtures import FixtureStore
from app.orchestrator import engine
from app.orchestrator.bus import EventBus

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "llm"
FIRST_MESSAGE = "Plan me a 5-day romantic trip to Udaipur and Jodhpur, mid-range budget."
CLARIFY_ANSWER = "We have dates: 10-15 Dec."

_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


@contextmanager
def block_external_sockets():
    """Raises if anything tries to connect to a non-loopback host. Local
    Postgres connections (loopback) are allowed through."""
    orig_connect = socket.socket.connect

    def guarded_connect(self, address, *a, **kw):
        host = address[0] if isinstance(address, tuple) else address
        if host not in _LOOPBACK:
            raise RuntimeError(f"blocked outbound network connection to {address!r}")
        return orig_connect(self, address, *a, **kw)

    socket.socket.connect = guarded_connect
    try:
        yield
    finally:
        socket.socket.connect = orig_connect


def _replay_gateway() -> LLMGateway:
    return LLMGateway(
        mode="replay",
        adapter_factories={},  # replay must never construct a real adapter
        budgeters={},
        fixture_store=FixtureStore(FIXTURES_DIR),
        log_call=None,
    )


@pytest.mark.phase3
@pytest.mark.ec("EC-F-05")
@pytest.mark.inv("INV-5")
@pytest.mark.asyncio
async def test_p3_01_replay_run_makes_zero_external_network_calls(async_session_maker):
    trip_id = f"zero-net-{uuid.uuid4().hex[:8]}"
    bus = EventBus(async_session_maker)
    gw = _replay_gateway()

    with block_external_sockets():
        bb = await engine.start_trip(trip_id, FIRST_MESSAGE, bus=bus, gateway=gw, session_factory=async_session_maker)
        assert bb.state == "CLARIFY"
        bb = await engine.submit_message(trip_id, CLARIFY_ANSWER, bus=bus, gateway=gw, session_factory=async_session_maker)
        # Phase 4: the real Clarification Agent may legitimately ask a 2nd
        # round (§4.2, capped at 2 by the engine regardless) -- close it out
        # with "you decide" so the scenario still reaches DONE deterministically.
        while bb.state == "CLARIFY":
            bb = await engine.submit_message(trip_id, "You decide", bus=bus, gateway=gw, session_factory=async_session_maker)

    assert bb.state == "DONE"
    assert bb.draft_plan is not None

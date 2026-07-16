"""EV-P3-10 / EC-F-08 / EC-I-10:

- A duplicate delivery carrying the same idempotency key executes exactly
  once; the second delivery returns the same result without re-running
  anything or spending tokens again.
- Two rapid concurrent submissions for the same trip serialize behind the
  per-trip lock (app/orchestrator/engine.py's `_trip_locks`) instead of
  racing each other for the same checkpoint row -- never an interleaved,
  double-executed run.

Both are tested at the CLARIFY wait-state (rather than via a second
post-DONE revision) because Phase 3's stub CRITIC_LOOP payload includes an
incrementing `round`, and only round=1's fixture was ever recorded against
live Groq/OpenAI (see PROGRESS.md); a *second* full pass through the state
chain would need a round=2 fixture this sandbox has no live keys to record.
Testing at CLARIFY exercises the identical lock/dedup machinery without that
fixture-data limitation.
"""

import asyncio
import uuid
from pathlib import Path

import pytest

from app.llm.client import LLMGateway
from app.llm.fixtures import FixtureStore
from app.orchestrator import engine
from app.orchestrator.blackboard import SECTION_BUILD_DOMAINS
from app.orchestrator.bus import EventBus
from app.orchestrator.persistence import load_checkpoint

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures" / "llm"
FIRST_MESSAGE = "Plan me a 5-day romantic trip to Udaipur and Jodhpur, mid-range budget."
CLARIFY_ANSWER = "We have dates: 10-15 Dec."


def _replay_gateway() -> LLMGateway:
    return LLMGateway(
        mode="replay",
        adapter_factories={},
        budgeters={},
        fixture_store=FixtureStore(FIXTURES_DIR),
        log_call=None,
    )


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-I-10")
async def test_p3_18_duplicate_idempotency_key_executes_exactly_once(async_session_maker):
    trip_id = f"idem-{uuid.uuid4().hex[:8]}"
    bus = EventBus(async_session_maker)
    gw = _replay_gateway()

    bb = await engine.start_trip(trip_id, FIRST_MESSAGE, bus=bus, gateway=gw, session_factory=async_session_maker)
    assert bb.state == "CLARIFY"

    key = "answer-key-1"
    first = await engine.submit_message(
        trip_id, CLARIFY_ANSWER, idempotency_key=key, bus=bus, gateway=gw, session_factory=async_session_maker
    )
    assert first.state == "DONE"
    spend_after_first = dict(first.token_spend)
    conversation_len_after_first = len(first.conversation)

    # Same key, different (irrelevant) message text -- must be a pure no-op:
    # no re-run, no new token spend, no new conversation turn.
    second = await engine.submit_message(
        trip_id, "this text should never be processed", idempotency_key=key,
        bus=bus, gateway=gw, session_factory=async_session_maker,
    )
    assert second.state == "DONE"
    assert second.token_spend == spend_after_first
    assert len(second.conversation) == conversation_len_after_first


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-08")
@pytest.mark.ec("EC-I-10")
@pytest.mark.inv("INV-4")
async def test_p3_18_two_concurrent_duplicate_submissions_serialize_and_dedup(async_session_maker):
    trip_id = f"serialize-{uuid.uuid4().hex[:8]}"
    bus = EventBus(async_session_maker)
    gw = _replay_gateway()

    bb = await engine.start_trip(trip_id, FIRST_MESSAGE, bus=bus, gateway=gw, session_factory=async_session_maker)
    assert bb.state == "CLARIFY"

    key = "double-tap-key"
    # Two "at once" submissions of the answer, same idempotency key -- as if
    # the client's double-tap retried the same request. Without the per-trip
    # lock these would race for the CLARIFY checkpoint row; with it, exactly
    # one fully executes and the other is a dedup no-op.
    results = await asyncio.gather(
        engine.submit_message(trip_id, CLARIFY_ANSWER, idempotency_key=key, bus=bus, gateway=gw, session_factory=async_session_maker),
        engine.submit_message(trip_id, CLARIFY_ANSWER, idempotency_key=key, bus=bus, gateway=gw, session_factory=async_session_maker),
    )

    for r in results:
        assert r.state == "DONE"
        assert key in r.processed_message_keys

    final = await load_checkpoint(async_session_maker, trip_id)
    assert final.state == "DONE"
    # No double-execution: SECTION_BUILD ran to completion exactly once, every
    # domain present exactly once (not duplicated candidates from a second
    # interleaved pass).
    assert final.state_history.count("SECTION_BUILD") == 1
    for domain in SECTION_BUILD_DOMAINS:
        assert domain in final.candidates
        assert len(final.candidates[domain]) == 1
    # Exactly one conversation turn was appended for the answer, not two.
    user_turns = [t for t in final.conversation if t.role == "user"]
    assert len(user_turns) == 2  # the original message + the one deduped answer


@pytest.mark.phase3
@pytest.mark.asyncio
@pytest.mark.ec("EC-F-08")
async def test_p3_18_per_trip_locks_dont_block_unrelated_trips(async_session_maker):
    trip_a = f"trip-a-{uuid.uuid4().hex[:8]}"
    trip_b = f"trip-b-{uuid.uuid4().hex[:8]}"
    bus = EventBus(async_session_maker)
    gw = _replay_gateway()

    # Two unrelated trips starting "concurrently" must not serialize behind
    # each other -- only same-trip_id operations share a lock.
    bb_a, bb_b = await asyncio.gather(
        engine.start_trip(trip_a, FIRST_MESSAGE, bus=bus, gateway=gw, session_factory=async_session_maker),
        engine.start_trip(trip_b, FIRST_MESSAGE, bus=bus, gateway=gw, session_factory=async_session_maker),
    )
    assert bb_a.state == "CLARIFY"
    assert bb_b.state == "CLARIFY"

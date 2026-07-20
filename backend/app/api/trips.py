import asyncio
import json
import logging
import uuid
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.auth import get_current_user_id, get_or_mint_guest_id
from app.models.traveller import TravellerProfile
from app.orchestrator import engine, get_default_bus
from app.orchestrator.blackboard import TERMINAL_STATES
from app.orchestrator.persistence import load_checkpoint
from app.rate_limit import limiter, trip_id_key

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1")

# EC-I-09: "10 MB paste into the prompt box" -- capped well before the
# request-body-size middleware (app/main.py) would even matter, with a
# friendly truncation rather than an outright rejection.
MAX_MESSAGE_CHARS = 8000

# Keep references so background tasks aren't garbage-collected mid-flight.
_background_tasks: set[asyncio.Task] = set()


def _fire_and_forget(coro: Any, *, trip_id: str | None = None) -> None:
    task = asyncio.create_task(coro)
    _background_tasks.add(task)
    if trip_id is not None:
        # EC-I-07: lets `DELETE /me` find and await this exact run.
        engine.register_running_task(trip_id, task)

    def _done(t: asyncio.Task) -> None:
        _background_tasks.discard(t)
        if t.cancelled():
            return
        exc = t.exception()
        if exc is not None:
            logger.exception("background orchestrator task failed", exc_info=exc)

    task.add_done_callback(_done)


def _session_factory() -> Any:
    from app.db.session import async_session_maker

    return async_session_maker


class CreateTripRequest(BaseModel):
    message: str


class CreateTripResponse(BaseModel):
    trip_id: str
    truncated: bool = False


class MessageRequest(BaseModel):
    message: str
    # EC-F-08/EC-I-10: a client-supplied idempotency key so a duplicate
    # delivery (double-tap, at-least-once retry) is a no-op instead of a
    # second execution / second token charge -- see
    # Blackboard.processed_message_keys / engine.submit_message.
    idempotency_key: str | None = None


class MessageResponse(BaseModel):
    status: str
    state: str
    truncated: bool = False


def _deep_merge(base: dict[str, Any], partial: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in partial.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


@router.post("/trips", response_model=CreateTripResponse)
# Phase 8 §4.5: "5/hour/IP (burst 2)". A separate, stricter short-window
# limit stacked on top would actively fight the phase's own acceptance
# test ("6th trip in an hour -> 429", i.e. the first 5 must succeed even in
# quick succession -- a real family planning session firing a few trips
# back to back) -- the hourly window itself already permits that natural
# burst. Documented trade-off, not an oversight.
@limiter.limit("5/hour")
async def create_trip(
    request: Request,
    body: CreateTripRequest,
    guest_id: str = Depends(get_or_mint_guest_id),
    owner_id: str | None = Depends(get_current_user_id),
) -> CreateTripResponse:
    truncated = len(body.message) > MAX_MESSAGE_CHARS
    message = body.message[:MAX_MESSAGE_CHARS] if truncated else body.message
    trip_id = str(uuid.uuid4())
    _fire_and_forget(
        engine.start_trip(trip_id, message, guest_id=guest_id, session_factory=_session_factory()),
        trip_id=trip_id,
    )
    _fire_and_forget(_record_trip_creation_metrics(trip_id, guest_id=guest_id, owner_id=owner_id))
    return CreateTripResponse(trip_id=trip_id, truncated=truncated)


async def _record_trip_creation_metrics(trip_id: str, *, guest_id: str, owner_id: str | None) -> None:
    """§12 "plan_generated" fires once the plan actually reaches DONE
    (engine.py); "return_visit" is about the SESSION, so it belongs at trip
    creation instead -- a second trip under the same identity (owner once
    logged in, guest_id before that) is the signal."""
    from sqlalchemy import func, select

    from app.db.models import Trip
    from app.metrics import record_event

    session_factory = _session_factory()
    async with session_factory() as session:
        identity_filter = (Trip.owner_id == owner_id) if owner_id else (Trip.guest_id == guest_id)
        prior_count = (
            await session.execute(select(func.count()).select_from(Trip).where(identity_filter, Trip.id != trip_id))
        ).scalar_one()

    if prior_count >= 1:
        await record_event(session_factory, "return_visit", trip_id=trip_id, owner_id=owner_id, guest_id=guest_id)


@router.get("/trips/{trip_id}/stream")
async def stream_trip(trip_id: str, request: Request) -> StreamingResponse:
    # EC-I-01: an unknown/deleted trip_id 404s rather than opening a stream
    # that would heartbeat forever with nothing to ever say. But a FRESH trip
    # races this check: create_trip fire-and-forgets start_trip and returns
    # immediately, the browser navigates and opens the EventSource, and the
    # first checkpoint (written only after INTAKE completes) may not exist
    # yet -- and EventSource treats a 404 as a PERMANENT failure (no retry,
    # per the SSE spec), leaving the UI stuck on "Getting started..."
    # forever. So poll briefly before concluding the trip doesn't exist.
    session_factory = _session_factory()
    bb = await load_checkpoint(session_factory, trip_id)
    for _ in range(20):  # up to ~5s -- replay-mode intake lands well inside this
        if bb is not None:
            break
        await asyncio.sleep(0.25)
        bb = await load_checkpoint(session_factory, trip_id)
    if bb is None:
        raise HTTPException(status_code=404, detail="trip not found")

    # Nothing else in this app ever calls engine.resume() -- a trip that
    # paused mid-run (STATE_TIMEOUT, PROVIDER_DOWN, BUDGET_EXHAUSTED; see
    # engine.py's _handle_timeout/_handle_provider_error/_handle_budget_exhausted,
    # all of which return StateResult(wait=True)) would otherwise sit stuck
    # forever with no recovery path, contradicting the "resumes on its own"
    # promise in the NoticeEvent/AdvisoryBanner copy the client shows for
    # exactly this case. A real client always opens (or reconnects) this
    # stream when it wants to see progress, so trigger the resume here.
    # `pending_questions is not None` excludes CLARIFY, which is correctly
    # idle waiting on a real user answer, not stuck -- re-running its
    # handler without a new message would reprocess the last answer.
    if (
        bb.state not in TERMINAL_STATES
        and bb.pending_questions is None
        and engine.get_running_task(trip_id) is None
    ):
        _fire_and_forget(engine.resume(trip_id, session_factory=session_factory), trip_id=trip_id)

    last_event_id_header = request.headers.get("last-event-id")
    try:
        last_event_id = int(last_event_id_header) if last_event_id_header else 0
    except ValueError:
        # A malformed header is a client quirk, not a server error -- treat
        # it as a fresh connect (full replay) instead of 500ing.
        last_event_id = 0
    bus = get_default_bus()

    async def event_source() -> AsyncGenerator[str, None]:
        async for event_id, payload in bus.stream(trip_id, last_event_id):
            if await request.is_disconnected():
                break
            if payload is None:
                yield ": heartbeat\n\n"
                continue
            data = json.dumps(payload)
            yield f"id: {event_id}\nevent: {payload['type']}\ndata: {data}\n\n"

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.post("/trips/{trip_id}/messages", response_model=MessageResponse)
@limiter.limit("30/hour", key_func=trip_id_key)
async def post_message(request: Request, trip_id: str, body: MessageRequest) -> MessageResponse:
    truncated = len(body.message) > MAX_MESSAGE_CHARS
    message = body.message[:MAX_MESSAGE_CHARS] if truncated else body.message
    session_factory = _session_factory()
    bb = await load_checkpoint(session_factory, trip_id)
    if bb is None:
        raise HTTPException(status_code=404, detail="trip not found")
    _fire_and_forget(
        engine.submit_message(
            trip_id, message, idempotency_key=body.idempotency_key, session_factory=session_factory
        ),
        trip_id=trip_id,
    )
    return MessageResponse(status="accepted", state=bb.state, truncated=truncated)


@router.put("/trips/{trip_id}/profile")
async def put_profile(trip_id: str, partial: dict[str, Any]) -> dict[str, Any]:
    session_factory = _session_factory()
    # Same per-trip lock as the engine entrypoints -- an unlocked
    # load-mutate-save here could clobber a checkpoint an in-flight run is
    # about to write (or be clobbered by it).
    async with engine._trip_lock(trip_id):
        bb = await load_checkpoint(session_factory, trip_id)
        if bb is None:
            raise HTTPException(status_code=404, detail="trip not found")

        # EC-B-08: after PROFILE_FREEZE the profile is the contract every
        # downstream agent scored against -- a panel edit can no longer be
        # merged silently; it must go through the revision flow.
        if bb.profile_frozen is not None:
            raise HTTPException(
                status_code=409,
                detail="profile is frozen for this trip -- send your change as a chat message so it can be applied as a revision",
            )

        merged_dict = _deep_merge(bb.profile.model_dump(mode="json"), partial)
        bb.profile = TravellerProfile.model_validate(merged_dict)

        from app.orchestrator.persistence import save_checkpoint

        await save_checkpoint(session_factory, bb)
        return bb.profile.model_dump(mode="json")


@router.get("/trips/{trip_id}/plan")
async def get_plan(trip_id: str) -> dict[str, Any]:
    session_factory = _session_factory()
    bb = await load_checkpoint(session_factory, trip_id)
    if bb is None:
        raise HTTPException(status_code=404, detail="trip not found")
    if bb.draft_plan is None:
        return {"state": bb.state, "plan": None}
    return {"state": bb.state, "plan": bb.draft_plan.model_dump(mode="json")}


@router.get("/meta/schema")
async def get_schema() -> dict[str, Any]:
    return TravellerProfile.model_json_schema()

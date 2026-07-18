import asyncio
import json
import logging
import uuid
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.models.traveller import TravellerProfile
from app.orchestrator import engine, get_default_bus
from app.orchestrator.persistence import load_checkpoint

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1")

# Keep references so background tasks aren't garbage-collected mid-flight.
_background_tasks: set[asyncio.Task] = set()


def _fire_and_forget(coro: Any) -> None:
    task = asyncio.create_task(coro)
    _background_tasks.add(task)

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


class MessageRequest(BaseModel):
    message: str


class MessageResponse(BaseModel):
    status: str
    state: str


def _deep_merge(base: dict[str, Any], partial: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in partial.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


@router.post("/trips", response_model=CreateTripResponse)
async def create_trip(body: CreateTripRequest) -> CreateTripResponse:
    trip_id = str(uuid.uuid4())
    _fire_and_forget(engine.start_trip(trip_id, body.message, session_factory=_session_factory()))
    return CreateTripResponse(trip_id=trip_id)


@router.get("/trips/{trip_id}/stream")
async def stream_trip(trip_id: str, request: Request) -> StreamingResponse:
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
async def post_message(trip_id: str, body: MessageRequest) -> MessageResponse:
    session_factory = _session_factory()
    bb = await load_checkpoint(session_factory, trip_id)
    if bb is None:
        raise HTTPException(status_code=404, detail="trip not found")
    _fire_and_forget(engine.submit_message(trip_id, body.message, session_factory=session_factory))
    return MessageResponse(status="accepted", state=bb.state)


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

"""Phase 8 §4.3/§4.4/§4.5: account-lifecycle endpoints -- guest-trip
adoption, "My Trips", delete-my-data, and the plan-quality feedback hook.
Deliberately separate from `app/api/trips.py` (the planning surface, which
stays untouched by auth -- trip_id-as-capability is still how every
trip-scoped planning endpoint works, per the "auth never gates planning"
guardrail).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import delete, select, update

from app.auth import get_current_user_id, read_guest_id, require_user
from app.db.models import Feedback, Trip
from app.orchestrator import engine, get_default_bus
from app.orchestrator.bus import EventBus
from app.rate_limit import limiter

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1")


def _session_factory() -> Any:
    from app.db.session import async_session_maker

    return async_session_maker


async def _await_running_task(trip_id: str) -> None:
    task = engine.get_running_task(trip_id)
    if task is None or task.done():
        return
    try:
        await asyncio.wait_for(task, timeout=10.0)
    except (TimeoutError, asyncio.CancelledError):
        pass
    except Exception:
        logger.exception("trip task raised while awaiting cancellation for trip_id=%s", trip_id)


async def cancel_and_delete_trip(trip_id: str, session_factory: Any, bus: EventBus) -> bool:
    """EC-I-07: cancels any in-flight generation for `trip_id` (waiting for
    it to notice at its next state boundary), notifies any live SSE
    subscriber, then cascades the delete across every trip-scoped table
    (`ON DELETE CASCADE` FKs, see the phase-8 migration). Returns False if
    the trip was already gone -- callers treat that as a no-op, making the
    whole operation idempotent (repeat call -> still 204)."""
    async with session_factory() as session:
        trip = await session.get(Trip, trip_id)
        if trip is None:
            return False
        trip.cancelled_at = datetime.now(timezone.utc)
        await session.commit()

    await _await_running_task(trip_id)

    await bus.publish_ephemeral(
        trip_id,
        {"type": "error", "code": "DELETED", "message": "This trip was deleted.", "recoverable": False},
    )

    async with session_factory() as session:
        await session.execute(delete(Trip).where(Trip.id == trip_id))
        await session.commit()
    return True


@router.get("/trips")
async def list_my_trips(user_id: str = Depends(require_user)) -> list[dict[str, Any]]:
    """§4.3 "My Trips": only ever owner-scoped -- there is no admin-style
    list-everything endpoint here (that's `/admin`, separately gated)."""
    session_factory = _session_factory()
    async with session_factory() as session:
        result = await session.execute(
            select(Trip).where(Trip.owner_id == user_id).order_by(Trip.created_at.desc())
        )
        trips = result.scalars().all()
    return [{"trip_id": t.id, "created_at": t.created_at.isoformat()} for t in trips]


class AdoptResponse(BaseModel):
    adopted_trip_ids: list[str]
    already_claimed_by_other: bool


@router.post("/auth/adopt", response_model=AdoptResponse)
async def adopt_guest_trips(request: Request, user_id: str = Depends(require_user)) -> AdoptResponse:
    """EC-I-02: atomic, race-safe ownership transfer of the guest cookie's
    trips to the now-logged-in user. The `WHERE owner_id IS NULL` in the
    UPDATE is what makes two concurrent adopt calls for the same guest_id
    race-safe at the database level -- whichever commits first claims every
    row; the second's UPDATE matches zero rows (already claimed), which we
    report as a clean, non-error `already_claimed_by_other` rather than a
    duplicate ownership row or a 409."""
    guest_id = read_guest_id(request)
    if guest_id is None:
        return AdoptResponse(adopted_trip_ids=[], already_claimed_by_other=False)

    session_factory = _session_factory()
    async with session_factory() as session:
        result = await session.execute(
            update(Trip)
            .where(Trip.guest_id == guest_id, Trip.owner_id.is_(None))
            .values(owner_id=user_id)
            .returning(Trip.id)
        )
        adopted_ids = [row[0] for row in result.fetchall()]
        await session.commit()

        other = await session.execute(
            select(Trip.id)
            .where(Trip.guest_id == guest_id, Trip.owner_id.isnot(None), Trip.owner_id != user_id)
            .limit(1)
        )
        already_claimed_by_other = other.first() is not None

    return AdoptResponse(adopted_trip_ids=adopted_ids, already_claimed_by_other=already_claimed_by_other)


@router.delete("/me", status_code=204)
async def delete_me(user_id: str = Depends(require_user)) -> Response:
    """§4.5 delete-my-data: cascades every trip this account owns. Idempotent
    by construction -- a second call simply finds zero owned trips left."""
    session_factory = _session_factory()
    bus = get_default_bus()
    async with session_factory() as session:
        result = await session.execute(select(Trip.id).where(Trip.owner_id == user_id))
        trip_ids = [row[0] for row in result.fetchall()]

    for trip_id in trip_ids:
        await cancel_and_delete_trip(trip_id, session_factory, bus)

    return Response(status_code=204)


@router.delete("/trips/{trip_id}", status_code=204)
async def delete_trip(trip_id: str, authorization: str | None = Header(default=None)) -> Response:
    """§4.5 "guest equivalent via trip-scoped token": `trip_id` itself is
    the capability, matching every other trip-scoped endpoint in this API --
    unless the trip has since been claimed by an account, in which case only
    that account may delete it."""
    session_factory = _session_factory()
    bus = get_default_bus()
    async with session_factory() as session:
        trip = await session.get(Trip, trip_id)
    if trip is not None and trip.owner_id is not None:
        user_id = await get_current_user_id(authorization)
        if user_id != trip.owner_id:
            raise HTTPException(status_code=403, detail="this trip belongs to a signed-in account")

    await cancel_and_delete_trip(trip_id, session_factory, bus)
    return Response(status_code=204)


class FeedbackRequest(BaseModel):
    trip_id: str
    section: str
    rating: Literal["up", "down"]
    comment: str | None = None


@router.post("/feedback", status_code=201)
# Unauthenticated writes into a table the admin panel aggregates -- cap the
# volume (and the free-text comment size, below) so it can't be used as a
# spam/bloat vector.
@limiter.limit("60/hour")
async def post_feedback(request: Request, body: FeedbackRequest) -> dict[str, str]:
    """§4.4 admin panel's plan-quality telemetry hook: thumbs per section."""
    if body.comment is not None and len(body.comment) > 2000:
        body.comment = body.comment[:2000]
    session_factory = _session_factory()
    async with session_factory() as session:
        trip = await session.get(Trip, body.trip_id)
        if trip is None:
            raise HTTPException(status_code=404, detail="trip not found")
        session.add(
            Feedback(trip_id=body.trip_id, section=body.section, rating=body.rating, comment=body.comment)
        )
        await session.commit()
    return {"status": "recorded"}

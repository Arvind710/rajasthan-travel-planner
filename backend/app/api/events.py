"""Problem-statement §12: `POST /events`, the one client-facing entry point
for product-metrics telemetry (link_clicked, felt_personal_survey -- events
only the frontend can observe). Server-originated events (plan_generated,
plan_exported, etc.) go straight through `app.metrics.record_event` from
their own call sites and never touch this endpoint.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.auth import get_current_user_id, read_guest_id
from app.metrics import EVENT_NAMES, record_event
from app.rate_limit import limiter

router = APIRouter(prefix="/api/v1")

# Only events a browser is actually the source of truth for -- a client
# claiming "plan_generated" or "regeneration_requested" would be trusting
# unverified client input for a metric the backend already knows firsthand.
CLIENT_FIREABLE_EVENTS = frozenset({"link_clicked", "felt_personal_survey"})


class TrackEventRequest(BaseModel):
    name: str
    trip_id: str | None = None
    properties: dict[str, Any] = Field(default_factory=dict)


def _session_factory() -> Any:
    from app.db.session import async_session_maker

    return async_session_maker


@router.post("/events", status_code=204)
@limiter.limit("60/minute")
async def track_event(
    request: Request,
    body: TrackEventRequest,
    owner_id: str | None = Depends(get_current_user_id),
) -> None:
    if body.name not in CLIENT_FIREABLE_EVENTS:
        raise HTTPException(status_code=400, detail=f"{body.name!r} is not a client-fireable event")
    if body.name not in EVENT_NAMES:
        raise HTTPException(status_code=400, detail=f"unknown event name {body.name!r}")

    guest_id = read_guest_id(request)
    await record_event(
        _session_factory(),
        body.name,
        trip_id=body.trip_id,
        owner_id=owner_id,
        guest_id=guest_id,
        properties=body.properties,
    )

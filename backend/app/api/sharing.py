"""Phase 8 §4.2: sharing endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.metrics import record_event
from app.orchestrator.persistence import load_checkpoint
from app.rate_limit import limiter
from app.sharing import (
    build_shared_payload,
    create_share_token,
    resolve_share_token,
    revoke_share_tokens,
)

router = APIRouter(prefix="/api/v1")


def _session_factory() -> Any:
    from app.db.session import async_session_maker

    return async_session_maker


class ShareRequest(BaseModel):
    expires_in_days: int | None = None


class ShareResponse(BaseModel):
    token: str
    share_url: str
    expires_at: str | None


class RevokeRequest(BaseModel):
    token: str | None = None


class RevokeResponse(BaseModel):
    revoked_count: int


@router.post("/trips/{trip_id}/share", response_model=ShareResponse)
# Every call mints and stores a fresh token row -- without a cap, anyone
# holding a trip id can grow the share_tokens table without bound.
@limiter.limit("30/hour")
async def create_share(request: Request, trip_id: str, body: ShareRequest) -> ShareResponse:
    session_factory = _session_factory()
    if await load_checkpoint(session_factory, trip_id) is None:
        raise HTTPException(status_code=404, detail="trip not found")

    from app.settings import settings

    row = await create_share_token(session_factory, trip_id, expires_in_days=body.expires_in_days)
    # §12: sharing a plan is both an export (share link) and the clearest
    # "I'm keeping this" signal the guest-first model has -- there's no
    # separate explicit save button (see app/db/models.py's ProductEvent
    # docstring), so this is the real "plan_saved" moment.
    await record_event(session_factory, "plan_exported", trip_id=trip_id, properties={"format": "share"})
    await record_event(session_factory, "plan_saved", trip_id=trip_id)
    return ShareResponse(
        token=row.token,
        share_url=f"{settings.PUBLIC_APP_BASE_URL}/s/{row.token}",
        expires_at=row.expires_at.isoformat() if row.expires_at else None,
    )


@router.post("/trips/{trip_id}/share/revoke", response_model=RevokeResponse)
async def revoke_share(trip_id: str, body: RevokeRequest) -> RevokeResponse:
    session_factory = _session_factory()
    count = await revoke_share_tokens(session_factory, trip_id, token=body.token)
    return RevokeResponse(revoked_count=count)


@router.get("/shared/{token}")
@limiter.limit("20/minute")
async def get_shared_plan(request: Request, token: str) -> dict[str, Any]:
    session_factory = _session_factory()
    row = await resolve_share_token(session_factory, token)
    if row is None:
        # EC-I-03: revoked/expired/never-existed all look identical from the
        # outside -- distinguishing them would leak whether a token was ever
        # valid. Response body carries zero plan data either way.
        raise HTTPException(status_code=410, detail="this shared link is no longer available")

    bb = await load_checkpoint(session_factory, row.trip_id)
    if bb is None or bb.draft_plan is None:
        raise HTTPException(status_code=410, detail="this shared link is no longer available")

    return build_shared_payload(bb.draft_plan.model_dump(mode="json"))

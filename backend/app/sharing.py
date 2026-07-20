"""Phase 8 §4.2: read-only share tokens.

Deliberately a plain module (not a class) -- every function takes a
`session_factory` explicitly, matching this repo's rule that DB-touching
code must never fall back to a process-global engine (see CLAUDE.md rule
#1).
"""

from __future__ import annotations

import secrets
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any, cast

from sqlalchemy import CursorResult, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ShareToken

SessionFactory = Callable[[], AsyncSession]


def generate_token() -> str:
    """32 random bytes, urlsafe-encoded -- unguessable enough that
    EC-I-03's "rate-limit `/shared/*` anyway" is defense in depth, not the
    primary control."""
    return secrets.token_urlsafe(32)


async def create_share_token(
    session_factory: SessionFactory, trip_id: str, *, expires_in_days: int | None = None
) -> ShareToken:
    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=expires_in_days) if expires_in_days is not None else None
    )
    async with session_factory() as session:
        row = ShareToken(trip_id=trip_id, token=generate_token(), expires_at=expires_at)
        session.add(row)
        await session.commit()
        await session.refresh(row)
        return row


def _is_active(row: ShareToken) -> bool:
    if row.revoked_at is not None:
        return False
    return not (row.expires_at is not None and row.expires_at <= datetime.now(timezone.utc))


async def get_or_create_active_share(session_factory: SessionFactory, trip_id: str) -> ShareToken:
    """Used internally (e.g. by PDF export's QR code) wherever *some*
    working share link is needed -- reuses an existing active one instead of
    minting a fresh token every time."""
    async with session_factory() as session:
        result = await session.execute(
            select(ShareToken)
            .where(ShareToken.trip_id == trip_id, ShareToken.revoked_at.is_(None))
            .order_by(ShareToken.created_at.desc())
        )
        for row in result.scalars():
            if _is_active(row):
                return row
    return await create_share_token(session_factory, trip_id)


async def resolve_share_token(session_factory: SessionFactory, token: str) -> ShareToken | None:
    """Returns the row only if it's currently active; None otherwise (the
    caller turns that into a 404/410 -- never distinguishing "never existed"
    from "revoked" in the response body, which would leak information)."""
    async with session_factory() as session:
        result = await session.execute(select(ShareToken).where(ShareToken.token == token))
        row = result.scalars().first()
    if row is None or not _is_active(row):
        return None
    return row


async def revoke_share_tokens(session_factory: SessionFactory, trip_id: str, *, token: str | None = None) -> int:
    """Revokes one specific token if given, else every still-active token
    for the trip. Returns the number of rows revoked (0 is a valid,
    idempotent outcome -- revoking an already-revoked token is a no-op)."""
    async with session_factory() as session:
        stmt = update(ShareToken).where(ShareToken.trip_id == trip_id, ShareToken.revoked_at.is_(None))
        if token is not None:
            stmt = stmt.where(ShareToken.token == token)
        stmt = stmt.values(revoked_at=datetime.now(timezone.utc))
        result = cast(CursorResult, await session.execute(stmt))
        await session.commit()
        return result.rowcount or 0


def build_shared_payload(plan_document: dict[str, Any]) -> dict[str, Any]:
    """§4.2: "never exposes PII beyond the plan content itself; owner name
    omitted". `PlanDocument` never carried an owner name/profile to begin
    with, so this is a narrow allow-list of exactly the plan tree -- adding
    a field here later must be a deliberate choice, not an accidental
    passthrough of some future top-level trip/profile dict."""
    return {"plan": plan_document}

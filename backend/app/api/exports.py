"""Phase 8 §4.1: export endpoints (PDF / ics / Google Maps list link)."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Response
from sqlalchemy import select

from app.db.models import PlanRecord
from app.export.ics import build_ics
from app.export.maps import build_day_maps_links
from app.export.pdf import render_plan_pdf
from app.metrics import record_event
from app.orchestrator.persistence import load_checkpoint
from app.settings import settings
from app.sharing import get_or_create_active_share

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1")


def _session_factory() -> Any:
    from app.db.session import async_session_maker

    return async_session_maker


async def _get_plan_record(session_factory: Any, trip_id: str) -> PlanRecord | None:
    async with session_factory() as session:
        result = await session.execute(
            select(PlanRecord).where(PlanRecord.trip_id == trip_id).order_by(PlanRecord.created_at.desc())
        )
        return result.scalars().first()


@router.get("/trips/{trip_id}/plan.pdf")
async def get_plan_pdf(trip_id: str) -> Response:
    session_factory = _session_factory()
    record = await _get_plan_record(session_factory, trip_id)
    if record is None or not record.document:
        raise HTTPException(status_code=404, detail="trip not found or has no plan yet")

    if record.pdf_cache is not None:
        # §6 acceptance criterion: "second request served from cache (log
        # proof)" -- this line *is* that proof.
        logger.info("plan_pdf_cache_hit trip_id=%s plan_version=%s", trip_id, record.version)
        await record_event(session_factory, "plan_exported", trip_id=trip_id, properties={"format": "pdf"})
        return Response(content=record.pdf_cache, media_type="application/pdf")

    bb = await load_checkpoint(session_factory, trip_id)
    if bb is None or bb.draft_plan is None:
        raise HTTPException(status_code=404, detail="trip not found or has no plan yet")

    share = await get_or_create_active_share(session_factory, trip_id)
    share_url = f"{settings.PUBLIC_APP_BASE_URL}/s/{share.token}"
    # WeasyPrint is pure-CPU and can take seconds on a big plan -- run it on
    # a worker thread so an uncached PDF request doesn't freeze the event
    # loop (and with it every live SSE stream and in-flight generation).
    pdf_bytes = await asyncio.to_thread(render_plan_pdf, bb, share_url)
    logger.info("plan_pdf_cache_miss trip_id=%s plan_version=%s bytes=%d", trip_id, record.version, len(pdf_bytes))

    async with session_factory() as session:
        row = await session.get(PlanRecord, record.id)
        if row is not None:
            row.pdf_cache = pdf_bytes
            row.pdf_cached_at = datetime.now(timezone.utc)
            await session.commit()

    await record_event(session_factory, "plan_exported", trip_id=trip_id, properties={"format": "pdf"})
    return Response(content=pdf_bytes, media_type="application/pdf")


@router.get("/trips/{trip_id}/plan.ics")
async def get_plan_ics(trip_id: str) -> Response:
    session_factory = _session_factory()
    bb = await load_checkpoint(session_factory, trip_id)
    if bb is None or bb.draft_plan is None:
        raise HTTPException(status_code=404, detail="trip not found or has no plan yet")
    ics_bytes = build_ics(bb)
    await record_event(session_factory, "plan_exported", trip_id=trip_id, properties={"format": "ics"})
    return Response(
        content=ics_bytes,
        media_type="text/calendar",
        headers={"Content-Disposition": 'attachment; filename="rajasthan-trip.ics"'},
    )


@router.get("/trips/{trip_id}/maps")
async def get_plan_maps(trip_id: str) -> dict[str, Any]:
    session_factory = _session_factory()
    bb = await load_checkpoint(session_factory, trip_id)
    if bb is None or bb.draft_plan is None:
        raise HTTPException(status_code=404, detail="trip not found or has no plan yet")
    return {"links": build_day_maps_links(bb.draft_plan)}

"""Phase 8 §4.5/EC-G-07: the user-facing half of the nightly link-recheck
job -- reading a plan's stale-entity flags, and the "one-tap replacement"
that re-runs the stays agent for exactly one city (never the whole
pipeline, never other cities' picks)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from app.agents import profile as profile_agent
from app.agents import stays as stays_agent
from app.agents.dateutil_ import resolve_start_date
from app.db.models import City, PlanRecord
from app.llm import get_default_gateway
from app.orchestrator.persistence import load_checkpoint, save_checkpoint
from app.rate_limit import limiter, trip_id_key

router = APIRouter(prefix="/api/v1")


def _session_factory() -> Any:
    from app.db.session import async_session_maker

    return async_session_maker


async def _get_plan_record(session_factory: Any, trip_id: str) -> PlanRecord | None:
    from sqlalchemy import select

    async with session_factory() as session:
        result = await session.execute(
            select(PlanRecord).where(PlanRecord.trip_id == trip_id).order_by(PlanRecord.created_at.desc())
        )
        return result.scalars().first()


@router.get("/trips/{trip_id}/stale-flags")
async def get_stale_flags(trip_id: str) -> dict[str, Any]:
    session_factory = _session_factory()
    record = await _get_plan_record(session_factory, trip_id)
    if record is None:
        raise HTTPException(status_code=404, detail="trip not found")
    return {"stale_entity_flags": record.stale_entity_flags or []}


@router.post("/trips/{trip_id}/stays/refresh")
# This endpoint spends real LLM tokens (it re-runs the stays agent) on a
# trip_id-capability alone -- without a per-trip cap anyone holding a trip
# id could drain the daily Groq budget one city-refresh at a time (INV-5).
@limiter.limit("6/hour", key_func=trip_id_key)
async def refresh_stays_for_city(request: Request, trip_id: str, city_id: str) -> dict[str, Any]:
    session_factory = _session_factory()
    bb = await load_checkpoint(session_factory, trip_id)
    if bb is None or bb.draft_plan is None or bb.profile_frozen is None:
        raise HTTPException(status_code=404, detail="trip not found or has no finished plan")
    record = await _get_plan_record(session_factory, trip_id)
    if record is None:
        raise HTTPException(status_code=404, detail="trip not found")

    async with session_factory() as session:
        city = await session.get(City, city_id)
        if city is None:
            raise HTTPException(status_code=404, detail="city not found")

        dials = profile_agent.compute_dials(bb.profile_frozen)
        start_date = resolve_start_date(bb.hard_constraints)
        recs, _splurge, tokens = await stays_agent.build_stays_section(
            session,
            get_default_gateway(),
            trip_id=trip_id,
            city_sequence=[(city_id, city.name)],
            profile_frozen=bb.profile_frozen,
            taste_vector=bb.taste_vector,
            dials=dials,
            hard_constraints=bb.hard_constraints,
            month=start_date.month,
        )

    updated = False
    if recs:
        new_rec = recs[0]
        bb.draft_plan.stays = [new_rec if s.city == city.name else s for s in bb.draft_plan.stays]
        updated = True

    await save_checkpoint(session_factory, bb)

    # Clear this city's stale flags now that a fresh pick has replaced it --
    # the one-tap replacement's whole point.
    async with session_factory() as session:
        row = await session.get(PlanRecord, record.id)
        if row is not None and row.stale_entity_flags:
            row.stale_entity_flags = [f for f in row.stale_entity_flags if f.get("city_id") != city_id]
            await session.commit()

    return {"updated": updated, "tokens_spent": tokens}

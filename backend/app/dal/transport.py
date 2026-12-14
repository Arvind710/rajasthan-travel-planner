import re

from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ModeRule, PracticalIntel, Rental, ScenicRoute
from app.db.models import TransportLeg as TransportLegRow
from app.models.kb import EntityEnvelope


async def intracity_note_for(session: AsyncSession, city_id: str) -> str | None:
    """Within-city transport note (metro/autos/e-rickshaws/ride-hailing) from
    the KB's `practical_intel` "Getting around {City}" rows -- data, not a
    hardcoded dict. Returns None if the city has no row (caller falls back to a
    reasonable generic recommendation)."""
    stmt = (
        select(PracticalIntel)
        .where(PracticalIntel.city_id == city_id, PracticalIntel.name.like("Getting around%"))
        .order_by(PracticalIntel.id)
        .limit(1)
    )
    row = (await session.execute(stmt)).scalars().first()
    return row.description if row else None


def leg_pattern_for(origin_city_id: str, destination_city_id: str) -> str:
    """The `mode_rules.leg_pattern` naming convention used by real seed data
    (see ingestion/seeds/seed_minimal.json): "{origin}_{destination}"."""
    return f"{origin_city_id}_{destination_city_id}"


async def mode_rules_for(session: AsyncSession, leg_pattern: str) -> list[ModeRule]:
    """Every rule that could apply to this leg: an exact `leg_pattern` match
    or the "any" wildcard -- `recommend_mode()` itself ranks specific over
    general, so both must be handed to it."""
    stmt = select(ModeRule).where(or_(ModeRule.leg_pattern == leg_pattern, ModeRule.leg_pattern == "any")).order_by(ModeRule.id)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def legs_between(session: AsyncSession, origin_city_id: str, destination_city_id: str) -> list[EntityEnvelope]:
    """KB-known transport_legs rows for this exact directed pair (e.g. named
    train services) -- a real KB gap today (see PROGRESS.md: erail.py only
    seeds origin/dest/mode, no train number/class/booking-window text), so an
    empty result here is expected and must degrade to a generic mode-level
    note, never a fabricated train number."""
    stmt = select(TransportLegRow).where(
        TransportLegRow.origin_city_id == origin_city_id,
        TransportLegRow.destination_city_id == destination_city_id,
    ).order_by(TransportLegRow.id)
    result = await session.execute(stmt)
    return [
        EntityEnvelope(
            id=r.id, name=r.name, city_id=r.city_id, description=r.description,
            source_url=r.source_url, fetched_at=r.fetched_at, confidence=r.confidence,
            extra={"mode": r.mode},
        )
        for r in result.scalars().all()
    ]


_PRICE_RE = re.compile(r"(?:₹|rs\.?\s?)\s?([\d,]+)", re.IGNORECASE)


async def rentals_for(session: AsyncSession, city_id: str) -> list[dict[str, object]]:
    """Car-with-driver / self-drive rental options in `city_id`. `Rental` has
    no dedicated price column (schema gap) -- a day-rate is extracted from
    free-text `description` when present, otherwise flagged absent rather
    than guessed."""
    stmt = select(Rental).where(Rental.city_id == city_id, Rental.defunct.is_(False)).order_by(Rental.id)
    result = await session.execute(stmt)
    out = []
    for r in result.scalars().all():
        match = _PRICE_RE.search(r.description or "")
        out.append({
            "id": r.id,
            "name": r.name,
            "description": r.description,
            "source_url": r.source_url,
            "day_rate_inr": match.group(1).replace(",", "") if match else None,
        })
    return out


async def scenic_stops_for(session: AsyncSession, origin_city_id: str, destination_city_id: str) -> list[str]:
    """Scenic-route stop suggestions for a leg (§4.2: surfaced only when
    road_trip_appetite is high). Matched by a route whose `ordered_stops`
    begins/ends with this city pair, in either direction."""
    stmt = select(ScenicRoute).where(ScenicRoute.defunct.is_(False)).order_by(ScenicRoute.id)
    result = await session.execute(stmt)
    for route in result.scalars().all():
        stops = route.ordered_stops or []
        if not stops:
            continue
        if {stops[0], stops[-1]} == {origin_city_id, destination_city_id}:
            return stops
    return []


class ModeAdvice(BaseModel):
    recommended_mode: str | None
    veto_modes: list[str]
    reasoning: str

def recommend_mode(leg: str, profile: dict, month: int, rules: list) -> ModeAdvice:  # noqa: C901 -- known debt, a flat rule table
    """
    Evaluates transport mode rules.
    `rules` is a list of ModeRule objects from the database.
    """
    recommended = None
    vetoes = set()
    reasoning_parts = []

    # Sort rules: specific over general.
    # Heuristic: 'any' is least specific, then rank by number of predicates.
    sorted_rules = sorted(
        rules,
        key=lambda r: (r.leg_pattern != 'any', len(r.profile_predicates)),
        reverse=True
    )

    for rule in sorted_rules:
        # Match leg
        if rule.leg_pattern != 'any' and rule.leg_pattern != leg:
            continue

        # Match month
        if rule.months and month not in rule.months:
            continue

        # Match profile predicates
        match_profile = True
        for k, v in rule.profile_predicates.items():
            if profile.get(k) != v:
                match_profile = False
                break

        if not match_profile:
            continue

        # Rule matches! Apply it
        if rule.recommended_mode and not recommended:
            recommended = rule.recommended_mode

        if rule.veto_modes:
            vetoes.update(rule.veto_modes)

        if rule.reasoning_text:
            reasoning_parts.append(rule.reasoning_text)

    # Check if recommended is in vetoes
    if recommended in vetoes:
        recommended = None

    reasoning = " ".join(reasoning_parts)
    # INV-4: set iteration order depends on the per-process string hash seed;
    # this list feeds user-visible "Avoid: ..." strings, so sort it.
    return ModeAdvice(recommended_mode=recommended, veto_modes=sorted(vetoes), reasoning=reasoning)

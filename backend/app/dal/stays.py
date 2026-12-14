"""Data-access helpers for the Accommodation Agent (Phase 5 §4.1).

`search()` applies only the true hard filters (budget band/night, must-have
amenities, accessibility) -- §4.1's own rule order is "hard filters ->
taste-rank", so soft preferences (character, location) are surfaced via
`extra` for the agent's ranking step, never used to silently prune here.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dal.scoring import rating_fields
from app.db.models import Stay
from app.models.kb import EntityEnvelope

# BudgetProfile.budget_style -> allowed Stay.price_band values (cheapest
# first). "mixed" spans every band -- a mixed-style traveller deliberately
# wants some nights cheap and one splurge (see one_splurge_night logic in
# app/agents/stays.py), so it must never be hard-filtered out of the splurge
# band. Vocabulary matches what ingestion actually writes (see
# ingestion/seeds/seed_minimal.json): budget/mid_range/premium/splurge --
# there is no "ultra" price_band in practice even though a couple of rows
# carry "ultra" in the free-text `tier` field.
BANDS_BY_STYLE: dict[str, list[str]] = {
    "backpacker": ["budget"],
    "mid_range": ["budget", "mid_range"],
    "premium": ["mid_range", "premium"],
    "luxury": ["premium", "splurge"],
    "mixed": ["budget", "mid_range", "premium", "splurge"],
}

# Amenity keywords (case-insensitive, matched against Stay.amenities) that
# satisfy an accessibility hard constraint -- "lift ⇒ ground-floor" per §4.1.
ACCESSIBILITY_AMENITIES = {"lift", "elevator", "ground_floor", "ground-floor", "ground floor rooms"}
POOL_AMENITIES = {"pool", "swimming_pool", "swimming pool"}


async def search(
    session: AsyncSession,
    city_id: str,
    *,
    price_bands: list[str] | None = None,
    must_have_amenities: list[str] | None = None,
) -> list[EntityEnvelope]:
    """Non-defunct stays in `city_id` satisfying every hard filter given.
    A KB row with no `amenities` data at all can never satisfy a
    must-have-amenity requirement (never assumed present) -- this is a known,
    honestly-flagged KB sparsity gap (see PROGRESS.md), not a bug.
    """
    # Both exclusion conventions: the ingestion tombstone job
    # (ingestion/core/loader.py, EC-E-05) sets the `defunct` COLUMN -- the
    # tier="defunct" string is a legacy fixture convention. Filtering only
    # tier let a genuinely tombstoned stay keep being recommended.
    stmt = select(Stay).where(
        Stay.city_id == city_id,
        Stay.tier != "defunct",
        Stay.defunct.is_(False),
        Stay.quarantined.is_(False),
    ).order_by(Stay.id)
    result = await session.execute(stmt)
    stays = result.scalars().all()

    out: list[EntityEnvelope] = []
    for s in stays:
        if price_bands and s.price_band not in price_bands:
            continue
        amenities = {a.lower() for a in (s.amenities or [])}
        if must_have_amenities and not all(req.lower() in amenities for req in must_have_amenities):
            continue
        out.append(
            EntityEnvelope(
                id=s.id,
                name=s.name,
                city_id=s.city_id,
                geo_lat=s.geo_lat,
                geo_lon=s.geo_lon,
                description=s.description,
                source_url=s.source_url,
                fetched_at=s.fetched_at,
                confidence=s.confidence,
                kind=s.tier,
                extra={"tier": s.tier or "", "price_band": s.price_band or "", "amenities": sorted(amenities), **rating_fields(s.provenance)},
            )
        )
    return out

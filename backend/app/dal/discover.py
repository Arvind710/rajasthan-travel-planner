import re

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dal.retrieve import similar
from app.dal.taste import Dials, rank
from app.db.models import City
from app.models.kb import EntityEnvelope

# EC-E-12: known non-Latin-script names for seed cities, since there's no
# transliteration library dependency in this project -- a slug/trigram
# fallback alone can't bridge scripts (Devanagari vs Latin share no trigrams).
# Extend as new cities are seeded.
_CITY_SCRIPT_ALIASES: dict[str, str] = {
    "जयपुर": "jaipur",
    "जोधपुर": "jodhpur",
    "उदयपुर": "udaipur",
    "जैसलमेर": "jaisalmer",
    "पुष्कर": "pushkar",
    "बूंदी": "bundi",
    "माउंट आबू": "mount-abu",
}


def _slugify(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text


async def resolve_city(session: AsyncSession, name: str) -> City | None:
    """EC-E-12: resolves a free-text city name -- exact, misspelled
    ("Jaisalmir"), or a known non-Latin script variant ("जैसलमेर") -- to its
    canonical City row. Never raises on a miss; returns None so callers can
    fall back to an honest "not found" rather than crashing or silently
    matching nothing.
    """
    stripped = name.strip()

    alias_slug = _CITY_SCRIPT_ALIASES.get(stripped)
    if alias_slug is not None:
        result = await session.execute(select(City).where(City.slug == alias_slug))
        city = result.scalars().first()
        if city is not None:
            return city

    slug = _slugify(stripped)
    result = await session.execute(select(City).where(City.slug == slug))
    city = result.scalars().first()
    if city is not None:
        return city

    # Trigram fallback for same-script misspellings (e.g. "Jaisalmir").
    result = await session.execute(
        select(City)
        .where(func.similarity(City.name, stripped) > 0.3)
        .order_by(func.similarity(City.name, stripped).desc())
        .limit(1)
    )
    return result.scalars().first()


async def list_cities(session: AsyncSession) -> list[City]:
    """All non-defunct, non-quarantined DESTINATION cities -- the candidate
    pool for the Destination & Routing Agent's circuit enumeration. Gateways
    (item #2: entry points like Delhi, only ever the arrival-leg origin) are
    excluded so they never become a place the plan sends you to. Ordered
    explicitly (INV-4): an unordered SELECT's row order isn't guaranteed stable
    across executions, which would make score-tie-breaking in circuit
    enumeration non-deterministic run to run."""
    result = await session.execute(
        select(City)
        .where(City.defunct.is_(False), City.quarantined.is_(False), City.is_gateway.is_(False))
        .order_by(City.id)
    )
    return list(result.scalars().all())


async def resolve_gateway(session: AsyncSession, name: str) -> City | None:
    """Resolve a traveller's free-text home origin ("Delhi", "New Delhi",
    "दिल्ली") to a KB gateway city, or None if it isn't a known gateway. Reuses
    resolve_city's exact/misspelling/script matching, then keeps the result
    only if it's actually flagged a gateway -- so a destination city name never
    masquerades as an arrival origin."""
    city = await resolve_city(session, name)
    return city if city is not None and city.is_gateway else None


async def query(session: AsyncSession, text_query: str, city: str | None = None, domains: list[str] | None = None, taste_vector: dict[str, float] | None = None, dials: Dials | None = None) -> list[EntityEnvelope]:
    """
    Cross-domain taste search: fan out to per-domain searches, merge by normalized score.
    """
    if domains is None:
        domains = ["attractions", "stays", "experiences", "viewpoints"]

    if taste_vector is None:
        taste_vector = {}

    all_candidates = []

    # 1. Fan out to domains
    for domain in domains:
        # Get similar records in each domain. When a city filter applies,
        # over-fetch: filtering in Python AFTER a k=10 vector LIMIT could
        # return zero rows for a city whose matches all sit past the top-10.
        candidates = await similar(session, text_query, domain, k=50 if city else 10)

        # Filter by city if provided
        if city:
            candidates = [c for c in candidates if c['entity'].city_id == city][:10]

        all_candidates.extend(candidates)

    # 2. Merge and rank
    ranked = rank(all_candidates, None, taste_vector, dials) # similarity already done in retrieve

    # 3. Format output
    out = []
    for r in ranked:
        e = r.entity
        out.append(
            EntityEnvelope(
                id=e.id,
                name=e.name,
                city_id=e.city_id,
                description=e.description,
                source_url=e.source_url,
                confidence=e.confidence
            )
        )

    return out

"""Deterministic, operator-authored taste-tagger.

`architecture.md` §3.1 specs `taste_tags` as the substrate the DAL taste-scorer
(`app/dal/scoring.py`, `w_taste=0.45`) ranks against. Crucially, that scorer
dots entity taste_tags against the traveller's *taste_vector*, whose keys are
the 11 `Interest` categories (app/models/traveller.py: forts_palaces,
desert_dunes, wildlife, food, crafts_textiles, spirituality_temples,
architecture_stepwells, photography, nightlife, wellness, rural_life) -- NOT the
fine 65-term `tag_vocab`. The golden-trip fixture tags with those 11 categories
for exactly this reason. So this tagger emits interest-category tags (matching
the scorer + fixture), at the fixture's weight scale (~3-9), from each entity's
OWN real signals (kind / OSM tags / cuisine / amenities / name / description).

Zero app LLM quota; nothing asserts a new fact -- every tag is a classification
of data already on the row (which carries a real source_url).
"""
import asyncio
import logging
import re
from typing import Any

from sqlalchemy import select

from app.db.models import (
    Attraction,
    Event,
    Experience,
    Market,
    Restaurant,
    Stay,
    TagVocab,
    TasteTag,
    Viewpoint,
    WildlifePark,
)
from app.db.session import async_session_maker

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# The 11 Interest categories the taste-scorer actually ranks against.
INTERESTS = [
    "forts_palaces", "desert_dunes", "wildlife", "food", "crafts_textiles",
    "spirituality_temples", "architecture_stepwells", "photography",
    "nightlife", "wellness", "rural_life",
]

STRONG = 8.0   # this entity is primarily about the interest
MED = 5.0      # meaningful secondary signal
WEAK = 3.0     # incidental

TAGGABLE_MODELS = [Attraction, Stay, Restaurant, Experience, Viewpoint, WildlifePark, Event, Market]


def _kd(entity: Any) -> dict[str, Any]:
    kd = getattr(entity, "kind_data", None)
    if isinstance(kd, dict) and kd:
        return kd
    prov = getattr(entity, "provenance", None)
    if isinstance(prov, dict) and isinstance(prov.get("osm"), dict):
        return prov["osm"]
    return {}


def _text(entity: Any) -> str:
    return " ".join([getattr(entity, "name", "") or "", getattr(entity, "description", "") or ""]).lower()


def _has(text: str, *words: str) -> bool:
    return any(re.search(rf"\b{re.escape(w)}", text) for w in words)


def _keep_strongest(out: dict[str, float], tag: str, weight: float) -> None:
    if out.get(tag, 0.0) < weight:
        out[tag] = weight


def _tag_attraction(e: Any, txt: str, kd: dict) -> dict[str, float]:
    out: dict[str, float] = {}
    kind = (getattr(e, "kind", "") or "").lower()
    if _has(kind, "fort", "castle") or _has(txt, "fort", "garh", "citadel", "palace", "mahal", "haveli", "cenotaph", "chhatri"):
        _keep_strongest(out, "forts_palaces", STRONG if _has(kind, "fort", "castle") or "palace" in kind else MED)
    if kind == "temple" or kd.get("religion") or _has(txt, "temple", "mandir", "shrine", "dargah", "ghat", "pilgrim", "jain"):
        _keep_strongest(out, "spirituality_temples", STRONG)
    if _has(txt, "stepwell", "baori", "baoli", "kund") or _has(kind, "archaeological", "monument", "ruins", "memorial"):
        _keep_strongest(out, "architecture_stepwells", STRONG)
    if _has(txt, "wildlife", "sanctuary", "tiger", "leopard", "national park") or "zoo" in kind:
        _keep_strongest(out, "wildlife", STRONG)
    if _has(txt, "desert", "dune", "sand"):
        _keep_strongest(out, "desert_dunes", MED)
    if kind in ("park", "garden", "nature_reserve") or _has(txt, "garden", "bagh", "lake", "sunset", "sunrise", "view"):
        _keep_strongest(out, "photography", MED)
    if _has(txt, "market", "bazaar", "bazar"):
        _keep_strongest(out, "crafts_textiles", MED)
    if not out:  # a real sight with no strong signal is still photogenic sightseeing
        out["photography"] = WEAK
    return out


def _tag_restaurant(e: Any, txt: str, kd: dict) -> dict[str, float]:
    out = {"food": STRONG}
    if _has(txt, "bar", "lounge", "pub", "rooftop", "brewery"):
        out["nightlife"] = MED
    return out


def _tag_stay(e: Any, txt: str, kd: dict) -> dict[str, float]:
    out: dict[str, float] = {}
    tier = (getattr(e, "tier", "") or "").lower()
    if _has(txt, "palace", "mahal", "haveli", "heritage") or "palace" in tier or "heritage" in tier:
        out["forts_palaces"] = MED
    if _has(txt, "spa", "wellness", "ayurveda", "yoga", "retreat"):
        out["wellness"] = STRONG
    if _has(txt, "desert camp", "tent", "dune", "camp"):
        out["desert_dunes"] = MED
    return out


def _tag_viewpoint(e: Any, txt: str, kd: dict) -> dict[str, float]:
    out = {"photography": STRONG}
    if _has(txt, "fort", "palace"):
        out["forts_palaces"] = WEAK
    return out


def _tag_experience(e: Any, txt: str, kd: dict) -> dict[str, float]:
    out: dict[str, float] = {}
    if _has(txt, "camel", "dune", "desert"):
        out["desert_dunes"] = STRONG
    if _has(txt, "jeep", "safari", "wildlife", "tiger", "leopard", "bird"):
        out["wildlife"] = STRONG
    if _has(txt, "cooking", "food", "culinary", "thali", "dinner"):
        out["food"] = MED
    if _has(txt, "craft", "pottery", "block print", "bandhani", "textile", "artisan", "workshop", "puppet"):
        out["crafts_textiles"] = STRONG
    if _has(txt, "folk", "dance", "kalbeliya", "cultural", "music"):
        _keep_strongest(out, "crafts_textiles", MED)
    if _has(txt, "boat", "cruise", "sunset", "photo"):
        out["photography"] = MED
    if _has(txt, "spa", "yoga", "ayurveda", "wellness", "meditation"):
        out["wellness"] = STRONG
    if _has(txt, "village", "rural", "farm", "countryside"):
        out["rural_life"] = STRONG
    if _has(txt, "cycling", "cycle", "trek", "hike", "walk"):
        _keep_strongest(out, "rural_life", MED)
    if not out:
        out["crafts_textiles"] = WEAK
    return out


def _tag_wildlife(e: Any, txt: str, kd: dict) -> dict[str, float]:
    out = {"wildlife": 9.0}
    if _has(txt, "bird", "keoladeo", "wetland"):
        out["photography"] = MED
    return out


def _tag_market(e: Any, txt: str, kd: dict) -> dict[str, float]:
    return {"crafts_textiles": STRONG}


def _tag_event(e: Any, txt: str, kd: dict) -> dict[str, float]:
    out: dict[str, float] = {}
    if _has(txt, "religious", "temple", "puja", "aarti", "mahadev", "teej", "gangaur"):
        out["spirituality_temples"] = MED
    if _has(txt, "camel", "cattle", "craft", "fair", "mela", "folk"):
        _keep_strongest(out, "crafts_textiles", MED)
    if not out:
        out["crafts_textiles"] = WEAK
    return out


_DISPATCH = {
    "attractions": _tag_attraction,
    "restaurants": _tag_restaurant,
    "stays": _tag_stay,
    "viewpoints": _tag_viewpoint,
    "experiences": _tag_experience,
    "wildlife_parks": _tag_wildlife,
    "events": _tag_event,
    "markets": _tag_market,
}


async def main() -> None:
    async with async_session_maker() as session:
        # Ensure the 11 interest categories exist in tag_vocab (TasteTag.tag
        # FKs to it). Additive -- leaves the existing fine tag_vocab intact.
        present = set((await session.execute(select(TagVocab.tag))).scalars().all())
        for cat in INTERESTS:
            if cat not in present:
                session.add(TagVocab(tag=cat, description=f"Interest category: {cat}"))
        await session.commit()

        already: dict[str, set[str]] = {}
        for tbl, eid in (await session.execute(select(TasteTag.entity_table, TasteTag.entity_id))).all():
            already.setdefault(tbl, set()).add(eid)

        total_entities = 0
        total_tags = 0

        for model in TAGGABLE_MODELS:
            table = model.__tablename__
            fn = _DISPATCH[table]
            done = already.get(table, set())
            rows = (await session.execute(select(model))).scalars().all()
            candidates = [r for r in rows if r.id not in done]
            logger.info("%s: %d rows, %d to tag", table, len(rows), len(candidates))

            n = 0
            for e in candidates:
                for tag, weight in fn(e, _text(e), _kd(e)).items():
                    session.add(TasteTag(entity_table=table, entity_id=e.id, tag=tag, weight=weight))
                    total_tags += 1
                total_entities += 1
                n += 1
                if n % 200 == 0:
                    await session.commit()
            await session.commit()

        logger.info("Entities: %d tagged, %d taste_tags rows written.", total_entities, total_tags)
        await _tag_cities(session, already)


async def _tag_cities(session, already: dict[str, set[str]]) -> None:
    """City taste vectors aggregated UP from the city's own entities, scaled to
    the golden-fixture range (~3-9) so `routing.score_cities`'s raw_score/100
    lands at/above its 0.05 floor for well-matched cities -- otherwise a
    tag-rich city would score *below* a tagless one (floored 0.05)."""
    from collections import Counter

    from app.db.models import City

    done_cities = already.get("cities", set())
    id_to_city: dict[str, str] = {}
    for model in (Attraction, Stay, Restaurant, Experience, Viewpoint, Market):
        for eid, cid in (await session.execute(
            select(model.id, model.city_id).where(model.city_id.is_not(None))
        )).all():
            id_to_city[eid] = cid

    city_mass: dict[str, Counter] = {}
    for tbl, eid, tag, weight in (await session.execute(
        select(TasteTag.entity_table, TasteTag.entity_id, TasteTag.tag, TasteTag.weight)
    )).all():
        if tbl == "cities" or tag not in INTERESTS:
            continue
        cid = id_to_city.get(eid)
        if cid:
            city_mass.setdefault(cid, Counter())[tag] += weight

    city_ids = set((await session.execute(select(City.id))).scalars().all())
    written = 0
    for cid, counter in city_mass.items():
        if cid in done_cities or cid not in city_ids:
            continue
        # Keep only a city's DEFINING interests (top 4). taste_score adds a
        # 0.1 baseline per tag, so tagging a city with all 11 interests makes
        # content-rich cities score high on everything (content-volume bias);
        # the golden fixture deliberately uses 2-3 tags/city. Top-4 keeps the
        # signal and lets the expressed interest actually differentiate.
        top = counter.most_common(4)
        max_mass = top[0][1]
        for tag, mass in top:
            weight = round(2.0 + 7.0 * (mass / max_mass), 1)
            session.add(TasteTag(entity_table="cities", entity_id=cid, tag=tag, weight=weight))
            written += 1
    await session.commit()
    logger.info("Cities: %d city taste_tags rows written across %d cities.", written, len(city_mass))


if __name__ == "__main__":
    asyncio.run(main())

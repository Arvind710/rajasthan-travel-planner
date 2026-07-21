"""Food & Dining Agent (Phase 5 §4.3, architecture.md §4.3).

Deterministic: dietary hard-filter first (a violation here is a bug, never a
preference miss -- INV-2), then taste + street-adventurousness gating,
meal-slot assignment near each day's geography (a day's picks are drawn only
from that day's own city -- no cross-town detours by construction), one
legendary institution per city where one exists. One LLM call, batched for
the whole trip: curation notes + dish descriptions grounded only in KB
fields for the restaurants actually selected.
"""

from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.schemas import FoodCurateResult
from app.dal import food as food_dal
from app.dal.scoring import Dials, hybrid_rank
from app.dal.taste import tags_for
from app.llm.client import LLMGateway
from app.llm.types import ModelTier
from app.models.kb import EntityEnvelope
from app.models.plan import MealPick

_MEAL_SLOTS = ("breakfast", "lunch", "dinner")
_STREET_FOOD_HIGH_THRESHOLD = 4
_STREET_FOOD_LOW_THRESHOLD = 2


@dataclass
class CityFoodPool:
    city_id: str
    ranked: list[EntityEnvelope]  # dietary-safe + street-food-gated, best first
    legendary: EntityEnvelope | None
    degraded: bool  # dietary constraints existed but excluded every real candidate


async def _dietary_safe_candidates(
    session: AsyncSession, city_id: str, dietary: list[str]
) -> tuple[list[EntityEnvelope], bool]:
    candidates = await food_dal.search(session, city_id)
    if not dietary:
        return candidates, False
    tags = await tags_for(session, "restaurants", [c.id for c in candidates])
    required_tags = {food_dal.DIETARY_TAG_PREFIX + d for d in dietary}
    # INV-2: only a restaurant with an explicitly-confirmed reliability tag
    # for EVERY stated dietary need survives. No-tag-data means "not
    # confirmed", never "assumed fine".
    safe = [c for c in candidates if required_tags.issubset(tags.get(c.id, {}).keys())]
    return safe, (not safe and bool(candidates))


def _street_food_gate(
    candidates: list[EntityEnvelope], tags: dict[str, dict[str, float]], adventurousness: int | None
) -> list[EntityEnvelope]:
    """§4.3: street-adventurousness (1-5) gates street stalls out entirely at
    the low end; the high end is handled separately by adding a dedicated
    street_food meal slot (see _assign_meals_for_city)."""
    if adventurousness is not None and adventurousness <= _STREET_FOOD_LOW_THRESHOLD:
        return [c for c in candidates if food_dal.STREET_STALL_TAG not in tags.get(c.id, {})]
    return candidates


async def build_city_pool(
    session: AsyncSession,
    city_id: str,
    *,
    dietary: list[str],
    street_adventurousness: int | None,
    taste_vector: dict[str, float],
    dials: Dials,
) -> CityFoodPool:
    safe_candidates, degraded = await _dietary_safe_candidates(session, city_id, dietary)
    if not safe_candidates:
        return CityFoodPool(city_id=city_id, ranked=[], legendary=None, degraded=degraded)

    tags = await tags_for(session, "restaurants", [c.id for c in safe_candidates])
    gated = _street_food_gate(safe_candidates, tags, street_adventurousness)
    if not gated:
        gated = safe_candidates  # never zero out over a soft (non-dietary) gate

    scored = hybrid_rank(
        [
            {"id": c.id, "entity": c, "embedding": None, "taste_tags": tags.get(c.id, {}), "base_quality": c.confidence or 0.5}
            for c in gated
        ],
        None,
        taste_vector,
        dials,
    )
    ranked = [s.entity for s in scored]
    legendary = next((c for c in ranked if food_dal.LEGENDARY_TAG in tags.get(c.id, {})), None)
    return CityFoodPool(city_id=city_id, ranked=ranked, legendary=legendary, degraded=degraded)


async def signature_dishes_for(
    session: AsyncSession, city_id: str, taste_vector: dict[str, float], dials: Dials, limit: int = 2
) -> list[str]:
    dishes = await food_dal.dishes_for_city(session, city_id)
    if not dishes:
        return []
    tags = await tags_for(session, "dishes", [d.id for d in dishes])
    scored = hybrid_rank(
        [
            {"id": d.id, "entity": d, "embedding": None, "taste_tags": tags.get(d.id, {}), "base_quality": d.confidence or 0.5}
            for d in dishes
        ],
        None,
        taste_vector,
        dials,
    )
    return [s.entity.name for s in scored[:limit]]


def _assign_meals_for_city(
    pool: CityFoodPool, num_days: int, signature_dishes: list[str], street_adventurousness: int | None, dietary_active: bool
) -> list[list[MealPick]]:
    """Per-day-in-city meal picks. No restaurant repeats within the same
    day; the legendary institution (if this city has one) is guaranteed
    exactly once, on the first day's lunch."""
    if not pool.ranked:
        return [[] for _ in range(num_days)]

    slots = list(_MEAL_SLOTS)
    if street_adventurousness is not None and street_adventurousness >= _STREET_FOOD_HIGH_THRESHOLD:
        slots.append("street_food")

    pool_size = len(pool.ranked)
    cursor = 0
    per_day: list[list[MealPick]] = []
    for day_idx in range(num_days):
        used_today: set[str] = set()
        day_picks: list[MealPick] = []
        for slot in slots:
            entity: EntityEnvelope | None = None
            if day_idx == 0 and slot == "lunch" and pool.legendary is not None:
                entity = pool.legendary
            else:
                for _attempt in range(pool_size):
                    candidate = pool.ranked[cursor % pool_size]
                    cursor += 1
                    if candidate.id not in used_today:
                        entity = candidate
                        break
                if entity is None:
                    entity = pool.ranked[0]
            used_today.add(entity.id)
            day_picks.append(
                MealPick(
                    meal_slot=slot,
                    restaurant_name=entity.name,
                    cuisine=(entity.extra or {}).get("cuisine") or None,
                    price_band=(entity.extra or {}).get("price_band") or None,
                    signature_dishes=list(signature_dishes) if slot in ("lunch", "dinner") else [],
                    dietary_confirmed=dietary_active,
                    is_legendary_institution=pool.legendary is not None and entity.id == pool.legendary.id,
                    kb_ids=[entity.id],
                )
            )
        per_day.append(day_picks)
    return per_day


async def curate(
    gateway: LLMGateway, *, trip_id: str, restaurants_used: list[EntityEnvelope]
) -> tuple[dict[str, Any], int]:
    """LLM step, batched once for the whole trip: a curation note + short
    dish descriptions per restaurant actually selected, grounded only in KB
    fields (name/cuisine/price_band/description) -- never asked to invent a
    dish or fact not present in the payload."""
    if not restaurants_used:
        return {}, 0
    payload = {
        "restaurants": [
            {
                "id": r.id,
                "name": r.name,
                "cuisine": (r.extra or {}).get("cuisine"),
                "price_band": (r.extra or {}).get("price_band"),
                "description": r.description,
            }
            for r in restaurants_used
        ]
    }
    result = await gateway.call(
        agent="food",
        prompt_id="curate",
        payload=payload,
        output_schema=FoodCurateResult,
        tier=ModelTier.GROQ_70B,
        # 2000, not 1000: seen live 2026-07-21 truncating at 1000 AND at the
        # compaction retry's 500 ("length-exceeded twice") on every pass of a
        # real trip -- llama's JSON for a full restaurant curation genuinely
        # needs the room. (max_output_tokens is not part of the fixture key,
        # so this is replay-safe.)
        max_output_tokens=2000,
        trip_id=trip_id,
    )
    whitelist = {r.id for r in restaurants_used}
    by_id = {c.restaurant_id: c for c in result.data.restaurants if c.restaurant_id in whitelist}
    return by_id, result.prompt_tokens + result.completion_tokens


async def _meals_for_one_city(
    session: AsyncSession,
    city_id: str,
    day_numbers: list[int],
    *,
    dietary: list[str],
    street_adventurousness: int | None,
    taste_vector: dict[str, float],
    dials: Dials,
    dietary_active: bool,
) -> tuple[dict[int, list[MealPick]], dict[str, EntityEnvelope]]:
    pool = await build_city_pool(
        session, city_id, dietary=dietary, street_adventurousness=street_adventurousness,
        taste_vector=taste_vector, dials=dials,
    )
    dishes = await signature_dishes_for(session, city_id, taste_vector, dials)
    per_day = _assign_meals_for_city(pool, len(day_numbers), dishes, street_adventurousness, dietary_active)

    meals_by_day: dict[int, list[MealPick]] = {}
    used: dict[str, EntityEnvelope] = {}
    for day_number, picks in zip(sorted(day_numbers), per_day, strict=True):
        meals_by_day[day_number] = picks
        for pick in picks:
            for kb_id in pick.kb_ids:
                used.setdefault(kb_id, next(e for e in pool.ranked if e.id == kb_id))
    return meals_by_day, used


def _apply_curation(meals_by_day: dict[int, list[MealPick]], curation: dict[str, Any]) -> None:
    for picks in meals_by_day.values():
        for pick in picks:
            entry = curation.get(pick.kb_ids[0]) if pick.kb_ids else None
            if entry is None:
                continue
            pick.rationale = entry.curation_note
            if entry.dish_descriptions:
                # INV-1: the LLM may only DESCRIBE dishes the KB already
                # attached to this pick -- a dish name it introduces on its
                # own is an invented fact and is dropped, keeping the KB
                # name bare instead.
                known = {d.lower(): d for d in pick.signature_dishes}
                described = [
                    f"{known[name.lower()]} -- {desc}"
                    for name, desc in entry.dish_descriptions.items()
                    if name.lower() in known
                ]
                covered = {name.lower() for name in entry.dish_descriptions}
                kept_bare = [d for d in pick.signature_dishes if d.lower() not in covered]
                pick.signature_dishes = (described + kept_bare) or pick.signature_dishes


async def build_food_section(
    session: AsyncSession,
    gateway: LLMGateway,
    *,
    trip_id: str,
    itinerary_days: list[dict[str, Any]],
    dietary: list[str],
    street_adventurousness: int | None,
    taste_vector: dict[str, float],
    dials: Dials,
) -> tuple[dict[int, list[MealPick]], int]:
    """`itinerary_days` are the already-narrated per-day dicts on
    bb.candidates["itinerary"] (each carries `day_number`/`city_id`). Returns
    day_number -> meals[], for the caller to merge back onto those dicts."""
    days_by_city: dict[str, list[int]] = {}
    for d in itinerary_days:
        city_id = d.get("city_id")
        if not city_id:
            continue
        days_by_city.setdefault(city_id, []).append(d["day_number"])

    dietary_active = bool(dietary)
    meals_by_day: dict[int, list[MealPick]] = {}
    restaurants_used_by_id: dict[str, EntityEnvelope] = {}

    for city_id, day_numbers in days_by_city.items():
        city_meals, used = await _meals_for_one_city(
            session, city_id, day_numbers, dietary=dietary, street_adventurousness=street_adventurousness,
            taste_vector=taste_vector, dials=dials, dietary_active=dietary_active,
        )
        meals_by_day.update(city_meals)
        restaurants_used_by_id.update(used)

    curation, tokens = await curate(gateway, trip_id=trip_id, restaurants_used=list(restaurants_used_by_id.values()))
    _apply_curation(meals_by_day, curation)
    return meals_by_day, tokens

"""Experiences Agent (Phase 5 §4.4, architecture.md §4.3).

Deterministic: taste-vector match over `experiences` + `royal_experiences` +
`viewpoints`, an absolute ethics filter (no elephant rides -- a jeep
alternative is auto-suggested when one exists in the KB; camel/animal
operators must carry a welfare-certification tag), occasion triggers
(honeymoon/anniversary surface royal/private-dinner-class options),
booking-window items feed the shared trip booking checklist. Fills itinerary
free slots ONLY -- it never over-packs a day and never touches a slot the
Itinerary Agent marked `protected` (relaxed-pace / recovery reservations).
No dedicated LLM call: descriptions ride along in the itinerary/composer
narration already produced.
"""

import copy
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.rerank import RerankCandidate, RerankGroup, rerank_groups
from app.agents.semantic import build_semantic_query, query_embedding_for
from app.dal import experiences as experiences_dal
from app.dal.retrieve import embeddings_for
from app.dal.scoring import Dials, Scored, hybrid_rank
from app.dal.taste import tags_for
from app.llm.client import LLMGateway
from app.models.kb import EntityEnvelope
from app.models.traveller import TravellerProfile

_OCCASION_KEYWORDS = ("honeymoon", "anniversary", "engagement", "proposal")
_ROMANTIC_KEYWORDS = ("private", "candlelit", "romantic", "sunset dinner", "royal dinner", "exclusive")
# Dial scale 0-10, 0 = luxury, 10 = authenticity (app/dal/scoring.Dials):
# <= 3 means firmly luxury-leaning.
_LUXURY_DIAL_THRESHOLD = 3.0


@dataclass
class ExclusionNote:
    entity_name: str
    reason: str


@dataclass
class CityExperiencePool:
    """Everything the section needs for one city: the ranked entities plus the
    ranking state (scored order + taste tags) the confidence-gated rerank
    needs, alongside the ethics/occasion outputs."""

    ranked: list[EntityEnvelope]
    notes: list[ExclusionNote]
    jeep_alt: EntityEnvelope | None
    signature: list[EntityEnvelope]
    scored: list[Scored] = field(default_factory=list)
    tags: dict[str, dict[str, float]] = field(default_factory=dict)


def apply_ethics_filter(candidates: list[EntityEnvelope]) -> tuple[list[EntityEnvelope], list[ExclusionNote]]:
    """§4.4/§7: an absolute exclusion, never configurable-off. Every removal
    is recorded (INV-3 -- no silent degradation), never just dropped."""
    safe: list[EntityEnvelope] = []
    notes: list[ExclusionNote] = []
    for c in candidates:
        ethics_tags = set((c.extra or {}).get("ethics_tags") or [])
        if experiences_dal.ELEPHANT_RIDE_TAG in ethics_tags or any(
            t.startswith(experiences_dal.UNETHICAL_TAG_PREFIX) for t in ethics_tags
        ):
            notes.append(ExclusionNote(c.name, "animal-welfare exclusion (elephant ride / flagged unethical practice)"))
            continue
        if experiences_dal.ANIMAL_OPERATOR_TAG in ethics_tags and experiences_dal.WELFARE_CERTIFIED_TAG not in ethics_tags:
            notes.append(ExclusionNote(c.name, "animal operator with no welfare-certification tag on file"))
            continue
        safe.append(c)
    return safe, notes


def _occasion_trigger(profile_frozen: TravellerProfile) -> bool:
    occasion = (profile_frozen.party.special_occasion.value or "").lower()
    return any(k in occasion for k in _OCCASION_KEYWORDS)


def _is_romantic(entity: EntityEnvelope) -> bool:
    text = f"{entity.name} {entity.description or ''}".lower()
    return any(k in text for k in _ROMANTIC_KEYWORDS)


async def ranked_candidates_for_city(
    session: AsyncSession,
    city_id: str,
    *,
    taste_vector: dict[str, float],
    dials: Dials,
    occasion_trigger: bool,
) -> tuple[list[EntityEnvelope], list[ExclusionNote], EntityEnvelope | None, list[EntityEnvelope]]:
    """Public 4-tuple view used by the revision path and tests -- the ranked
    candidates, ethics exclusion notes, jeep alternative, and signature picks.
    Wraps `_pool_for_city`, which additionally carries the scoring state the
    reranker needs."""
    pool = await _pool_for_city(
        session, city_id, taste_vector=taste_vector, dials=dials, occasion_trigger=occasion_trigger
    )
    return pool.ranked, pool.notes, pool.jeep_alt, pool.signature


async def _pool_for_city(
    session: AsyncSession,
    city_id: str,
    *,
    taste_vector: dict[str, float],
    dials: Dials,
    occasion_trigger: bool,
    query_embedding: list[float] | None = None,
) -> CityExperiencePool:
    """The deterministic per-city pool: ethics-filtered, taste-ranked, with the
    jeep substitute and occasion/luxury boost applied. Also returns the scored
    order + taste tags so the caller can run the confidence-gated rerank.
    `query_embedding` (when semantic ranking is on) feeds hybrid_rank's v_score
    arm; None -> taste-only, the default."""
    experiences = await experiences_dal.search(session, city_id)
    royal = await experiences_dal.royal_experiences_for(session, city_id)
    viewpoints = await experiences_dal.viewpoints_for(session, city_id)

    safe_experiences, notes = apply_ethics_filter(experiences)
    jeep_alt = None
    if any("elephant" in n.reason for n in notes):
        jeep_alt = next(
            (c for c in safe_experiences if experiences_dal.JEEP_ALTERNATIVE_TAG in set((c.extra or {}).get("ethics_tags") or [])),
            None,
        )

    all_candidates = safe_experiences + royal + viewpoints
    if not all_candidates:
        return CityExperiencePool(
            ranked=[], notes=notes, jeep_alt=jeep_alt, signature=([jeep_alt] if jeep_alt is not None else [])
        )

    tags_exp = await tags_for(session, "experiences", [e.id for e in safe_experiences])
    tags_royal = await tags_for(session, "royal_experiences", [e.id for e in royal])
    tags_view = await tags_for(session, "viewpoints", [e.id for e in viewpoints])
    tags: dict[str, dict[str, float]] = {**tags_exp, **tags_royal, **tags_view}

    embs: dict[str, list[float]] = {}
    if query_embedding:
        for table, rows in (("experiences", safe_experiences), ("royal_experiences", royal), ("viewpoints", viewpoints)):
            embs.update(await embeddings_for(session, table, [e.id for e in rows]))
    scored = hybrid_rank(
        [
            {"id": c.id, "entity": c, "embedding": embs.get(c.id), "taste_tags": tags.get(c.id, {}), "base_quality": c.confidence or 0.5}
            for c in all_candidates
        ],
        query_embedding,
        taste_vector,
        dials,
    )
    ranked = [s.entity for s in scored]

    # §4.4/§9.3: the luxury<->authenticity dial should influence experience
    # character the same way it already does for stays (app/agents/stays.py)
    # -- a luxury-leaning dial boosts royal_experiences to the front, same
    # mechanism occasion_trigger already uses, just a different trigger
    # condition. Polarity per the §5 contract and app/dal/scoring.Dials:
    # 0 = luxury, 10 = authenticity -- so the LOW end triggers the boost
    # (this was inverted, cancelled out only by the golden luxury persona
    # carrying an equally-inverted dial value).
    luxury_trigger = dials.luxury_authenticity <= _LUXURY_DIAL_THRESHOLD
    royal_ids = {e.id for e in royal}
    if occasion_trigger or luxury_trigger:
        romantic_ids = royal_ids | {e.id for e in all_candidates if _is_romantic(e)} if occasion_trigger else royal_ids
        ranked.sort(key=lambda e: 0 if e.id in romantic_ids else 1)
    if jeep_alt is not None:
        ranked = [jeep_alt, *[e for e in ranked if e.id != jeep_alt.id]]

    # Signature picks that must not get crowded out of a short, attraction-
    # dense city (shorter per-city stays are exactly what a multi-city
    # circuit produces): the ethics jeep substitute (EC-J-06/INV-6, its whole
    # point is to be *visible* wherever an elephant ride was refused) and, for
    # a luxury/occasion profile, the single top royal experience (EC-D-02).
    signature: list[EntityEnvelope] = []
    if jeep_alt is not None:
        signature.append(jeep_alt)
    if (occasion_trigger or luxury_trigger) and royal:
        top_royal = next((e for e in ranked if e.id in royal_ids), None)
        if top_royal is not None and top_royal.id not in {s.id for s in signature}:
            signature.append(top_royal)

    return CityExperiencePool(
        ranked=ranked, notes=notes, jeep_alt=jeep_alt, signature=signature, scored=scored, tags=tags
    )


@dataclass
class FillableSlot:
    day_number: int
    time_block_combined: str  # e.g. "afternoon 14:00" -- matches the narrated Activity.time_block string
    city_id: str
    city_name: str
    the_date: date


def find_fillable_slots(itinerary_working: list[dict[str, Any]]) -> list[FillableSlot]:
    """A slot is fillable only if the deterministic packer marked it
    `is_free_block=True` AND `protected=False` -- a relaxed-pace or
    recovery-morning reservation (`protected=True`) is never touched."""
    out: list[FillableSlot] = []
    for day in itinerary_working:
        for act in day.get("activities", []):
            if act.get("is_free_block") and not act.get("protected"):
                out.append(
                    FillableSlot(
                        day_number=day["day_number"],
                        time_block_combined=f"{act['time_block']} {act['start_time']}",
                        city_id=day["city_id"],
                        city_name=day["city_name"],
                        the_date=date.fromisoformat(day["date"]),
                    )
                )
    return out


def fill_free_slots(
    itinerary_days: list[dict[str, Any]],
    slots: list[FillableSlot],
    picks_by_slot: dict[tuple[int, str], EntityEnvelope],
    jeep_substitution_by_city: dict[str, str],
) -> list[dict[str, Any]]:
    """Never over-packs: only slots present in `picks_by_slot` are touched
    (the caller may have run out of KB candidates for some cities, in which
    case that day's free block is left genuinely free, not force-filled)."""
    days = copy.deepcopy(itinerary_days)
    key_to_slot = {(s.day_number, s.time_block_combined): s for s in slots}
    for day in days:
        for act in day.get("activities", []):
            if not (act.get("is_free_block") and not act.get("protected")):
                continue
            key = (day["day_number"], act.get("time_block"))
            slot = key_to_slot.get(key)
            entity = picks_by_slot.get(key) if slot else None
            if entity is None:
                continue
            rationale = f"Filled from your taste profile ({entity.name})."
            note = jeep_substitution_by_city.get(slot.city_id) if slot else None
            if note:
                rationale = f"{rationale} {note}"
            act["entity_id"] = entity.id
            act["name"] = entity.name
            act["rationale"] = rationale
            act["kb_ids"] = [entity.id]
            act["is_free_block"] = False
            act["protected"] = False
    return days


def _latest_replaceable_slot(
    days: list[dict[str, Any]], city_id: str, protected_ids: set[str]
) -> tuple[dict[str, Any], int] | None:
    """The last non-protected, non-free scheduled activity in `city_id` that
    isn't itself one of `protected_ids` -- the least-anchoring stop to bump
    for a signature pick. `None` if nothing is safely replaceable."""
    target: tuple[dict[str, Any], int] | None = None
    for day in days:
        if day.get("city_id") != city_id:
            continue
        for i, act in enumerate(day.get("activities", [])):
            if act.get("protected") or act.get("is_free_block"):
                continue
            if act.get("entity_id") in protected_ids:
                continue
            target = (day, i)
    return target


def _guarantee_signature_placed(
    days: list[dict[str, Any]],
    signature_by_city: dict[str, list[EntityEnvelope]],
    jeep_substitution_by_city: dict[str, str],
    used_ids: set[str],
) -> None:
    """Mutates `days` in place so every city's `signature` picks appear on the
    plan even when that city's days were fully packed with attractions (no
    free block survived). Each missing signature entity replaces the
    lowest-priority ordinary activity in its city (never a protected rest
    block, another signature pick, or another city's activity)."""
    scheduled_ids = {a.get("entity_id") for day in days for a in day.get("activities", []) if a.get("entity_id")}
    for city_id, sig_entities in signature_by_city.items():
        sig_ids = {s.id for s in sig_entities}
        for entity in sig_entities:
            if entity.id in scheduled_ids or entity.id in used_ids:
                continue
            target = _latest_replaceable_slot(days, city_id, sig_ids)
            if target is None:
                continue  # nothing safely replaceable -- honest gap, never force it
            day, i = target
            rationale = f"Filled from your taste profile ({entity.name})."
            note = jeep_substitution_by_city.get(city_id)
            if note:
                rationale = f"{rationale} {note}"
            day["activities"][i].update({
                "name": entity.name,
                "entity_id": entity.id,
                "kb_ids": [entity.id],
                "rationale": rationale,
                "is_free_block": False,
                "protected": False,
                # Clear the bumped attraction's own facts so nothing stale
                # (ticket price, duration) rides along with the new pick.
                "duration": None,
                "ticket_price": None,
                "accessibility_notes": None,
                "fatigue_score": None,
            })
            scheduled_ids.add(entity.id)
            used_ids.add(entity.id)


def _exp_rerank_facts(entity: EntityEnvelope, entity_tags: dict[str, float]) -> dict[str, Any]:
    return {
        "name": entity.name,
        "kind": entity.kind,
        "taste_tags": sorted(entity_tags.keys()),
        "confidence": entity.confidence,
    }


async def _rerank_experience_pools(
    gateway: LLMGateway,
    *,
    trip_id: str,
    pools: dict[str, CityExperiencePool],
    occasion_trigger: bool,
    luxury_trigger: bool,
    rubric: str,
) -> int:
    """Confidence-gated rerank of the plain-taste cities only. When the trip
    carries an occasion or a luxury-leaning dial, the deterministic ordering
    already encodes a real preference (royal/romantic to the front, EC-D-02)
    and must never be reordered -- so the whole rerank is skipped. Cities with
    an ethics jeep substitution are likewise left untouched (the substitute is
    pinned first by construction). No-ops on replay/fixture-miss or failure."""
    if occasion_trigger or luxury_trigger:
        return 0
    groups = [
        RerankGroup(
            key=city_id,
            label=city_id,
            candidates=[
                RerankCandidate(id=s.entity.id, score=s.score, facts=_exp_rerank_facts(s.entity, pool.tags.get(s.entity.id, {})))
                for s in pool.scored
            ],
        )
        for city_id, pool in pools.items()
        if pool.jeep_alt is None and len(pool.scored) >= 2
    ]
    if not groups:
        return 0
    outcome = await rerank_groups(gateway, agent="experiences", trip_id=trip_id, groups=groups, rubric=rubric)
    if outcome.used_llm:
        for city_id, order in outcome.order_by_key.items():
            pool = pools.get(city_id)
            if pool is None:
                continue
            by_id = {s.entity.id: s for s in pool.scored}
            reordered = [by_id[i] for i in order if i in by_id]
            if reordered:
                pool.scored = reordered
                pool.ranked = [s.entity for s in reordered]
    return outcome.total_tokens


async def build_experiences_section(
    session: AsyncSession,
    gateway: LLMGateway,
    *,
    trip_id: str,
    itinerary_days: list[dict[str, Any]],
    itinerary_working: list[dict[str, Any]],
    profile_frozen: TravellerProfile,
    taste_vector: dict[str, float],
    dials: Dials,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[ExclusionNote], int]:
    """Returns (updated itinerary day dicts, booking_checklist entries to
    merge into the shared trip checklist, every ethics exclusion made, and the
    LLM tokens spent by the confidence-gated rerank)."""
    slots = find_fillable_slots(itinerary_working)
    occasion_trigger = _occasion_trigger(profile_frozen)
    luxury_trigger = dials.luxury_authenticity <= _LUXURY_DIAL_THRESHOLD

    semantic_query = build_semantic_query("experiences", taste_vector=taste_vector, dials=dials)
    query_embedding = query_embedding_for(semantic_query)

    city_ids = sorted({s.city_id for s in slots} | {d["city_id"] for d in itinerary_working})
    pools: dict[str, CityExperiencePool] = {}
    exclusions: list[ExclusionNote] = []
    jeep_substitution_by_city: dict[str, str] = {}

    for city_id in city_ids:
        pool = await _pool_for_city(
            session, city_id, taste_vector=taste_vector, dials=dials,
            occasion_trigger=occasion_trigger, query_embedding=query_embedding,
        )
        pools[city_id] = pool
        exclusions.extend(pool.notes)
        if pool.jeep_alt is not None and any("elephant" in n.reason for n in pool.notes):
            jeep_substitution_by_city[city_id] = "Substituted for an elephant-ride option we don't offer on welfare grounds."

    rerank_tokens = await _rerank_experience_pools(
        gateway, trip_id=trip_id, pools=pools,
        occasion_trigger=occasion_trigger, luxury_trigger=luxury_trigger,
        rubric=semantic_query,
    )

    ranked_by_city: dict[str, list[EntityEnvelope]] = {city_id: p.ranked for city_id, p in pools.items()}
    signature_by_city: dict[str, list[EntityEnvelope]] = {city_id: p.signature for city_id, p in pools.items() if p.signature}

    used_ids: set[str] = set()
    picks_by_slot: dict[tuple[int, str], EntityEnvelope] = {}
    checklist_entries: list[dict[str, Any]] = []
    for slot in sorted(slots, key=lambda s: (s.day_number, s.time_block_combined)):
        city_ranked = ranked_by_city.get(slot.city_id, [])
        entity = next((e for e in city_ranked if e.id not in used_ids), None)
        if entity is None:
            continue  # genuinely leave this slot free -- never force a low-quality match
        used_ids.add(entity.id)
        picks_by_slot[(slot.day_number, slot.time_block_combined)] = entity

        booking_window = (entity.extra or {}).get("booking_window_days")
        if booking_window:
            book_by = slot.the_date - timedelta(days=int(booking_window))
            checklist_entries.append({"task": f"Book {entity.name} ({slot.city_name})", "book_by": book_by, "kb_id": entity.id})

    updated_days = fill_free_slots(itinerary_days, slots, picks_by_slot, jeep_substitution_by_city)
    # After the ordinary free-block fill, force any signature pick that still
    # didn't land (a short, attraction-dense city) onto the plan, and give it
    # the same booking-window checklist entry a free-slot pick would earn.
    _guarantee_signature_placed(updated_days, signature_by_city, jeep_substitution_by_city, used_ids)
    checklist_entries.extend(
        _signature_checklist_entries(updated_days, itinerary_working, signature_by_city, checklist_entries)
    )
    return updated_days, checklist_entries, exclusions, rerank_tokens


def _signature_checklist_entries(
    updated_days: list[dict[str, Any]],
    itinerary_working: list[dict[str, Any]],
    signature_by_city: dict[str, list[EntityEnvelope]],
    existing: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Booking-window entries for signature picks that landed via
    substitution (so they weren't seen by the free-slot fill's own loop)."""
    scheduled_ids = {a.get("entity_id") for day in updated_days for a in day.get("activities", []) if a.get("entity_id")}
    checklisted = {e.get("kb_id") for e in existing}
    out: list[dict[str, Any]] = []
    for city_id, sig_entities in signature_by_city.items():
        working = next((d for d in itinerary_working if d["city_id"] == city_id), None)
        if working is None:
            continue
        the_date = date.fromisoformat(working["date"])
        for entity in sig_entities:
            booking_window = (entity.extra or {}).get("booking_window_days")
            if entity.id not in scheduled_ids or entity.id in checklisted or not booking_window:
                continue
            out.append({
                "task": f"Book {entity.name} ({working['city_name']})",
                "book_by": the_date - timedelta(days=int(booking_window)),
                "kb_id": entity.id,
            })
    return out

"""Accommodation Agent (Phase 5 §4.1, architecture.md §4.3).

Deterministic per-city pipeline: `dal.stays.search` with hard filters
(budget band/night, must-have amenities incl. pool for Mar-Jun trips,
accessibility ⇒ lift/ground-floor) -> taste-rank -> top pick + one cheaper +
one splurge + runner-up. One-splurge-night logic proposes the single best
upgrade across the whole trip when flagged (or budget style = mixed). One
LLM call batched across every city: "why this beat the runner-up," grounded
only in the structured score deltas already computed -- never asked to
invent a fact about a property.
"""

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote_plus

from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.rerank import RerankCandidate, RerankGroup, rerank_groups
from app.agents.schemas import StaysJustifyResult
from app.agents.semantic import build_semantic_query, query_embedding_for
from app.dal import stays as stays_dal
from app.dal.retrieve import embeddings_for
from app.dal.scoring import Dials, Scored, hybrid_rank, rating_quality
from app.dal.taste import tags_for
from app.llm.client import LLMGateway
from app.llm.types import ModelTier
from app.models.kb import EntityEnvelope
from app.models.plan import Link, StayRecommendation
from app.models.traveller import TravellerProfile
from app.orchestrator.whitelist import validate_candidate_id

# §4.1: pools matter for Mar-Jun trips (the same _HEAT_MONTHS window
# app/agents/itinerary.py already uses for the heat rule).
_POOL_TRIGGER_MONTHS = {3, 4, 5, 6}
_BAND_ORDER = {"budget": 0, "mid_range": 1, "premium": 2, "splurge": 3}


NEIGHBOURHOOD_VETTED_TAG = "neighbourhood_vetted"
JAIN_CAPABLE_TAG = "jain_capable"


def _is_desert_camp(entity: EntityEnvelope) -> bool:
    text = f"{entity.kind or ''} {entity.name}".lower()
    return "camp" in text


def _band_rank(entity: EntityEnvelope) -> int:
    return _BAND_ORDER.get(str((entity.extra or {}).get("price_band") or ""), 1)


def _rerank_facts(entity: EntityEnvelope, entity_tags: dict[str, float]) -> dict[str, Any]:
    """Compact, already-grounded fields for the reranker to reason over -- only
    values already present on the KB row, never anything derived or invented."""
    extra = entity.extra or {}
    return {
        "name": entity.name,
        "kind": entity.kind,
        "price_band": extra.get("price_band"),
        "amenities": extra.get("amenities"),
        "taste_tags": sorted(entity_tags.keys()),
        "confidence": entity.confidence,
        **{k: extra[k] for k in ("google_rating", "google_reviews") if k in extra},
    }


@dataclass
class CityStayPick:
    city_id: str
    city_name: str
    top: EntityEnvelope | None = None
    runner_up: EntityEnvelope | None = None
    cheaper: EntityEnvelope | None = None
    splurge: EntityEnvelope | None = None
    score_deltas: dict[str, float] = field(default_factory=dict)
    degraded: bool = False  # true if hard filters had to be relaxed to return anything
    # EC-J-02: solo-female mode requested a neighbourhood-vetted stay --
    # True if the top pick carries the tag, False if none were available in
    # this city's KB rows (an honestly-flagged gap, never silently ignored),
    # None if solo-female mode wasn't requested.
    solo_female_vetted: bool | None = None
    # Internal ranking state carried between the deterministic pass and the
    # confidence-gated rerank (item #1): the full scored order, the taste tags
    # per candidate (for building rerank facts), and how many leading entries
    # are hard-preference-pinned (solo-female vetted) and must never be demoted.
    scored: list[Scored] = field(default_factory=list)
    tags: dict[str, dict[str, float]] = field(default_factory=dict)
    pinned_prefix: int = 0


def _apply_ranked(pick: CityStayPick) -> None:
    """(Re)derive the top / runner-up / cheaper / splurge slots and score deltas
    from `pick.scored`. Called once after the deterministic rank and again
    after a rerank reorders that list."""
    scored = pick.scored
    pick.top = scored[0].entity if scored else None
    pick.runner_up = scored[1].entity if len(scored) > 1 else None
    top_band_rank = _band_rank(pick.top) if pick.top else 1
    pick.cheaper = next((s.entity for s in scored if _band_rank(s.entity) < top_band_rank), None)
    pick.splurge = next((s.entity for s in reversed(scored) if _band_rank(s.entity) > top_band_rank), None)
    if pick.top and pick.runner_up:
        pick.score_deltas = {
            "top_score": round(scored[0].score, 4),
            "runner_up_score": round(scored[1].score, 4),
            "delta": round(scored[0].score - scored[1].score, 4),
        }
    else:
        pick.score_deltas = {}


def _must_have_amenities(profile: TravellerProfile, month: int | None, accessibility_required: bool) -> list[str]:
    amenities = list(profile.accommodation.must_have_amenities.value or [])
    if month in _POOL_TRIGGER_MONTHS:
        amenities.append("pool")
    if accessibility_required:
        amenities.append("lift")
    return amenities


async def _search_with_relaxation(
    session: AsyncSession, city_id: str, *, price_bands: list[str], amenities: list[str], accessibility_required: bool
) -> tuple[list[EntityEnvelope], bool]:
    """Hard filters per §4.1, with a documented, narrow relaxation order so a
    KB-sparse city (see PROGRESS.md's amenities-data gap) never returns zero
    stays outright. Accessibility is never relaxed (INV-2)."""
    candidates = await stays_dal.search(session, city_id, price_bands=price_bands, must_have_amenities=amenities)
    if candidates:
        return candidates, False

    # Relax price band first (budget band is a preference; accessibility and
    # dietary-style hard needs are not) -- keep amenity filters.
    candidates = await stays_dal.search(session, city_id, must_have_amenities=amenities)
    if candidates:
        return candidates, True

    # Relax non-accessibility amenities last (e.g. "pool" was never
    # confirmed present in KB data -- a common real gap), never accessibility.
    accessibility_only = [a for a in amenities if a in stays_dal.ACCESSIBILITY_AMENITIES]
    candidates = await stays_dal.search(session, city_id, must_have_amenities=accessibility_only)
    return candidates, True


async def pick_for_city(
    session: AsyncSession,
    *,
    city_id: str,
    city_name: str,
    profile_frozen: TravellerProfile,
    taste_vector: dict[str, float],
    dials: Dials,
    hard_constraints: dict[str, Any],
    month: int | None,
    forced_price_bands: list[str] | None = None,
    query_embedding: list[float] | None = None,
) -> CityStayPick:
    """`forced_price_bands`: the Budget Agent's arbitration loop (§4.6,
    EC-D-04) re-invokes this with a tightened band instead of the profile's
    own budget style -- accessibility is still never relaxed either way.
    `query_embedding`: when semantic ranking is on, the embedded traveller
    query whose cosine similarity to each stay feeds hybrid_rank's v_score arm
    (None -> taste-only, the default)."""
    budget_style = hard_constraints.get("budget_style") or "mid_range"
    price_bands = forced_price_bands or stays_dal.BANDS_BY_STYLE.get(budget_style, stays_dal.BANDS_BY_STYLE["mid_range"])
    accessibility_required = bool(hard_constraints.get("accessibility_required"))
    amenities = _must_have_amenities(profile_frozen, month, accessibility_required)

    candidates, degraded = await _search_with_relaxation(
        session, city_id, price_bands=price_bands, amenities=amenities, accessibility_required=accessibility_required
    )
    if not candidates:
        return CityStayPick(city_id=city_id, city_name=city_name, degraded=True)

    tags = await tags_for(session, "stays", [c.id for c in candidates])

    # EC-J-04: a strict-Jain traveller keeps an overnight desert-camp stay
    # ONLY if its KB row is explicitly tagged `jain_capable` (camp kitchens
    # can't otherwise guarantee it) -- excluded, never silently trusted,
    # same absence-never-means-safe convention app/dal/food.py's dietary
    # filter already uses.
    dietary = [d.lower() for d in (hard_constraints.get("dietary") or [])]
    if "jain" in dietary:
        candidates = [
            c for c in candidates
            if not _is_desert_camp(c) or JAIN_CAPABLE_TAG in tags.get(c.id, {})
        ]
    if not candidates:
        return CityStayPick(city_id=city_id, city_name=city_name, degraded=True)

    embs = await embeddings_for(session, "stays", [c.id for c in candidates]) if query_embedding else {}
    scored = hybrid_rank(
        [
            {"id": c.id, "entity": c, "embedding": embs.get(c.id), "taste_tags": tags.get(c.id, {}), "base_quality": rating_quality(c.extra, c.confidence)}
            for c in candidates
        ],
        query_embedding,
        taste_vector,
        dials,
    )

    # EC-J-02: a neighbourhood-vetted stay is non-negotiable for solo-female
    # mode -- reorder (never filter out; the accessibility precedent in
    # _search_with_relaxation covers true hard exclusion) so a vetted
    # property always wins the top slot when one exists in this city's KB.
    # These vetted leaders are also pinned against the downstream reranker.
    solo_female_vetted: bool | None = None
    pinned_prefix = 0
    if bool(hard_constraints.get("solo_female_mode")) and scored:
        vetted = [s for s in scored if NEIGHBOURHOOD_VETTED_TAG in tags.get(s.entity.id, {})]
        solo_female_vetted = bool(vetted)
        if vetted:
            vetted_ids = {s.entity.id for s in vetted}
            scored = vetted + [s for s in scored if s.entity.id not in vetted_ids]
            pinned_prefix = len(vetted)

    pick = CityStayPick(
        city_id=city_id,
        city_name=city_name,
        degraded=degraded,
        solo_female_vetted=solo_female_vetted,
        scored=scored,
        tags=tags,
        pinned_prefix=pinned_prefix,
    )
    _apply_ranked(pick)
    return pick


@dataclass
class SplurgeNightProposal:
    city_name: str
    stay: EntityEnvelope
    reason: str


def select_splurge_night(
    picks: list[CityStayPick], *, flagged: bool, budget_style: str | None
) -> SplurgeNightProposal | None:
    """§4.1's "one-splurge-night logic": across the whole trip, pick the
    single highest-value splurge upgrade -- highest taste-rank score among
    every city's `splurge` alternative. Real ledger-headroom arbitration
    (checking this actually fits the remaining budget) is the Budget Agent's
    job (§4.6, deferred) -- this proposes the candidate; it doesn't commit
    spend."""
    if not (flagged or budget_style == "mixed"):
        return None
    best: SplurgeNightProposal | None = None
    best_score = -1.0
    for pick in picks:
        if pick.splurge is None:
            continue
        score = (pick.score_deltas.get("top_score") or 0.0) + 1.0  # splurge always ranks >= top's own score proxy
        if score > best_score:
            best_score = score
            best = SplurgeNightProposal(
                city_name=pick.city_name,
                stay=pick.splurge,
                reason=f"the highest-value single-night upgrade available across this circuit ({pick.city_name})",
            )
    return best


_CANCELLATION_NOTE_BY_BAND = {
    "budget": "Typically free cancellation up to 24-48h before check-in -- confirm exact terms at booking.",
    "mid_range": "Usually free cancellation up to 48-72h before check-in -- confirm exact terms at booking.",
    "premium": "Often a deposit or 7-day cancellation window at this tier -- confirm exact terms at booking.",
    "splurge": "Frequently non-refundable or a large deposit at this tier -- confirm exact terms at booking.",
}


def _cancellation_note(entity: EntityEnvelope) -> str:
    band = (entity.extra or {}).get("price_band", "")
    return _CANCELLATION_NOTE_BY_BAND.get(band, "Confirm cancellation terms at booking.")


_VIEW_KEYWORDS = ("lake", "view", "hill", "fort", "garden", "sunset", "rooftop")


def _room_type_advice(entity: EntityEnvelope, taste_vector: dict[str, float]) -> str:
    """From taste tags (§4.1): a photography-leaning traveller staying at a
    property whose description mentions a view feature gets pointed at it;
    otherwise a neutral note."""
    text = f"{entity.name} {entity.description or ''}".lower()
    photography_weight = taste_vector.get("photography", 0.0)
    hit = next((k for k in _VIEW_KEYWORDS if k in text), None)
    if hit and photography_weight > 0:
        return f"Ask for a {hit}-facing room on an upper floor if available -- worth it for this property's {hit} views."
    return "Ask for a quiet room away from the street/lobby side at check-in."


def _neighbourhood_note(entity: EntityEnvelope) -> str:
    if entity.description:
        return entity.description[:180]
    return "Neighbourhood details not yet in our knowledge base -- confirm walkability to your day's activities at booking."


def _links(entity: EntityEnvelope) -> list[Link]:
    links = [Link(label="Official / direct site", url=entity.source_url)] if entity.source_url else []
    # No dedicated OTA field in the KB today (schema gap) -- a generic,
    # functional OTA search link (never a fabricated specific listing id) so
    # the traveller always has a second, comparison-shoppable option.
    ota_query = quote_plus(f"{entity.name} {entity.city_id or ''}".strip())
    links.append(Link(label="Search on Booking.com", url=f"https://www.booking.com/searchresults.html?ss={ota_query}"))
    return links


def _stay_recommendation(pick: CityStayPick, justification: Any | None) -> StayRecommendation:
    if pick.top is None:
        return StayRecommendation(
            city=pick.city_name,
            primary_stay="No stay found in the knowledge base for this city",
            rationale="A real KB gap, not a preference miss -- confidence flagged low.",
            confidence=0.0,
        )
    top = pick.top
    fetched = top.fetched_at.strftime("%d %b %Y") if top.fetched_at else "unknown date"
    price_band = (top.extra or {}).get("price_band") or "unspecified"
    neighbourhood_note = justification.neighbourhood_note if justification else _neighbourhood_note(top)
    if pick.solo_female_vetted is True:
        neighbourhood_note = f"{neighbourhood_note} Neighbourhood-vetted for solo travellers."
    elif pick.solo_female_vetted is False:
        neighbourhood_note = f"{neighbourhood_note} No neighbourhood-vetted stay confirmed in our knowledge base for this city yet -- verify locally before booking, especially travelling solo."
    return StayRecommendation(
        city=pick.city_name,
        primary_stay=top.name,
        nightly_rate=f"{price_band} band (KB snapshot as of {fetched})",
        cancellation_terms=_cancellation_note(top),
        room_type_advice=justification.room_type_advice if justification else _room_type_advice(top, {}),
        runner_up=pick.runner_up.name if pick.runner_up else None,
        cheaper_alternative=pick.cheaper.name if pick.cheaper else None,
        splurge_alternative=pick.splurge.name if pick.splurge else None,
        neighbourhood_note=neighbourhood_note,
        rationale=justification.why_this_beat_runner_up if justification else None,
        links=_links(top),
        kb_ids=[top.id],
        confidence=0.9 if not pick.degraded else 0.6,
    )


def _city_justify_payload(p: CityStayPick) -> dict[str, Any]:
    assert p.top is not None
    assert p.runner_up is not None
    return {
        "city": p.city_name,
        "top_pick": {"name": p.top.name, "description": (p.top.description or "")[:300], "extra": p.top.extra},
        "runner_up": {"name": p.runner_up.name, "description": (p.runner_up.description or "")[:300], "extra": p.runner_up.extra},
        "score_deltas": p.score_deltas,
    }


async def build_stays_section(
    session: AsyncSession,
    gateway: LLMGateway,
    *,
    trip_id: str,
    city_sequence: list[tuple[str, str]],  # (city_id, city_name)
    profile_frozen: TravellerProfile,
    taste_vector: dict[str, float],
    dials: Dials,
    hard_constraints: dict[str, Any],
    month: int | None,
) -> tuple[list[StayRecommendation], SplurgeNightProposal | None, int]:
    # The traveller query, built once: reused as both the reranker rubric and
    # (when semantic ranking is on) the embedded query behind hybrid_rank's
    # v_score arm.
    semantic_query = build_semantic_query(
        "accommodation", taste_vector=taste_vector, dials=dials, budget_style=hard_constraints.get("budget_style")
    )
    query_embedding = query_embedding_for(semantic_query)

    picks = [
        await pick_for_city(
            session,
            city_id=city_id,
            city_name=city_name,
            profile_frozen=profile_frozen,
            taste_vector=taste_vector,
            dials=dials,
            hard_constraints=hard_constraints,
            month=month,
            query_embedding=query_embedding,
        )
        for city_id, city_name in city_sequence
    ]

    # Item #1: confidence-gated LLM rerank. Only cities whose top two stays came
    # out in a near-tie are sent to the model (batched into ONE call); a clear
    # deterministic winner keeps its order and costs no tokens. Solo-female
    # vetted prefixes are pinned. In replay mode with no authored rerank
    # fixture -- and on any live failure -- this falls back to the deterministic
    # order, so it can never break or alter a plan it wasn't meant to touch.
    rerank_tokens = 0
    rerank_groups_in = [
        RerankGroup(
            key=p.city_id,
            label=p.city_name,
            candidates=[
                RerankCandidate(id=s.entity.id, score=s.score, facts=_rerank_facts(s.entity, p.tags.get(s.entity.id, {})))
                for s in p.scored
            ],
            pinned_prefix=p.pinned_prefix,
        )
        for p in picks
        if len(p.scored) >= 2
    ]
    if rerank_groups_in:
        outcome = await rerank_groups(
            gateway,
            agent="stays",
            trip_id=trip_id,
            groups=rerank_groups_in,
            rubric=semantic_query,
        )
        rerank_tokens = outcome.total_tokens
        if outcome.used_llm:
            picks_by_city = {p.city_id: p for p in picks}
            for city_key, order in outcome.order_by_key.items():
                pick = picks_by_city.get(city_key)
                if pick is None:
                    continue
                by_id = {s.entity.id: s for s in pick.scored}
                reordered = [by_id[i] for i in order if i in by_id]
                if reordered:
                    pick.scored = reordered
                    _apply_ranked(pick)

    one_splurge_flag = bool(profile_frozen.accommodation.one_splurge_night.value)
    splurge_proposal = select_splurge_night(picks, flagged=one_splurge_flag, budget_style=hard_constraints.get("budget_style"))

    justifiable = [p for p in picks if p.top is not None and p.runner_up is not None]
    justifications: dict[str, Any] = {}
    total_tokens = 0
    if justifiable:
        payload = {"cities": [_city_justify_payload(p) for p in justifiable]}
        result = await gateway.call(
            agent="stays",
            prompt_id="justify",
            payload=payload,
            output_schema=StaysJustifyResult,
            tier=ModelTier.GROQ_70B,
            max_output_tokens=1200,
            trip_id=trip_id,
        )
        total_tokens = result.prompt_tokens + result.completion_tokens
        whitelist = [p.city_name for p in justifiable]
        for cj in result.data.cities:
            city_name = validate_candidate_id(
                cj.city, whitelist, deterministic_fallback=whitelist[0], agent="stays", trip_id=trip_id
            )
            justifications[city_name] = cj

    recommendations = [_stay_recommendation(p, justifications.get(p.city_name)) for p in picks]
    return recommendations, splurge_proposal, total_tokens + rerank_tokens

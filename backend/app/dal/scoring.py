import math
from typing import Any

from pydantic import BaseModel


class Dials(BaseModel):
    iconic_offbeat: float = 5.0 # 0=iconic, 10=offbeat
    luxury_authenticity: float = 5.0 # 0=luxury, 10=authenticity
    crowd_tolerance: float = 5.0 # 0=hate crowds, 10=love crowds

# Bayesian-shrunk Google rating: a 4.8 from 12 reviews should not outrank a
# 4.5 from 6,000. Few reviews pull the rating toward a typical 4.0.
RATING_PRIOR_MEAN = 4.0
RATING_PRIOR_WEIGHT = 50  # reviews' worth of weight given to the prior


def rating_fields(provenance: dict[str, Any] | None) -> dict[str, Any]:
    """The Google rating and review count from a KB row's provenance, if both
    are present and numeric. Empty dict otherwise (callers merge it into
    EntityEnvelope.extra, so rows without ratings keep their old payloads)."""
    prov = provenance or {}
    try:
        rating = float(prov["google_rating"])
        reviews = int(prov["google_reviews"])
    except (KeyError, TypeError, ValueError):
        return {}
    if not (0 < rating <= 5) or reviews <= 0:
        return {}
    return {"google_rating": rating, "google_reviews": reviews}


def rating_quality(extra: dict[str, Any] | None, fallback: float | None) -> float:
    """0..1 quality from the shrunk rating (3.0 -> 0, 5.0 -> 1). Falls back to
    the source-confidence value the rankers used before ratings were wired in."""
    fields = rating_fields(extra)
    if not fields:
        return fallback if fallback is not None else 0.5
    n = fields["google_reviews"]
    shrunk = (n * fields["google_rating"] + RATING_PRIOR_WEIGHT * RATING_PRIOR_MEAN) / (n + RATING_PRIOR_WEIGHT)
    return max(0.0, min(1.0, (shrunk - 3.0) / 2.0))


class Scored(BaseModel):
    id: str
    entity: Any
    score: float

def taste_score(entity_tags: dict[str, float], taste_vector: dict[str, float], dials: Dials) -> float:
    """
    Computes a normalized weighted dot-product of entity tags and user interest weights,
    adjusted by dial settings.

    Dial adjustments (0 to 10 scale, default 5):
    - iconic_offbeat: <5 boosts 'iconic', >5 boosts 'offbeat'
    - luxury_authenticity: <5 boosts 'polished'/'luxury', >5 boosts 'immersive'/'authentic'
    - crowd_tolerance: <5 penalizes 'crowded'/'crowded-early'
    """
    score = 0.0
    for tag, weight in entity_tags.items():
        # Baseline for a tag the user did NOT express. Expressed interests
        # are normalized to sum to 1 (see profile.compute_taste_vector), so
        # each sits in ~[0.09, 1.0]. The old default of 1.0 sat ABOVE every
        # expressed weight -- an entity tagged with interests the traveller
        # never asked for outranked one matching what they explicitly asked
        # for, inverting personalization. 0.1 ~= the even-split weight
        # across the interest vocabulary: mild neutral interest, never
        # louder than a stated one; structural tags (iconic/offbeat/luxury/
        # authentic/crowded) still get their dial multipliers applied on
        # top of it, so the dials keep real effect.
        user_weight = taste_vector.get(tag, 0.1)

        # Dial adjustments
        if tag == "iconic" and dials.iconic_offbeat < 5.0:
            user_weight *= 1.0 + (5.0 - dials.iconic_offbeat) * 0.2
        elif tag == "offbeat" and dials.iconic_offbeat > 5.0:
            user_weight *= 1.0 + (dials.iconic_offbeat - 5.0) * 0.2

        if tag in ["luxury", "polished"] and dials.luxury_authenticity < 5.0:
            user_weight *= 1.0 + (5.0 - dials.luxury_authenticity) * 0.2
        elif tag in ["authentic", "immersive"] and dials.luxury_authenticity > 5.0:
            user_weight *= 1.0 + (dials.luxury_authenticity - 5.0) * 0.2

        if tag in ["crowded", "crowded-early"] and dials.crowd_tolerance < 5.0:
            user_weight *= max(0.1, 1.0 - (5.0 - dials.crowd_tolerance) * 0.2)

        score += weight * user_weight

    return score

def hybrid_rank(candidates: list[dict], query_embedding: list[float] | None, taste_vector: dict[str, float], dials: Dials, w_vec: float = 0.4, w_taste: float = 0.45, w_quality: float = 0.15) -> list[Scored]:
    """
    Ranks candidates based on a combination of vector similarity, taste matching, and base quality.
    `candidates` should be a list of dicts with 'id', 'entity', 'embedding', 'taste_tags', and 'base_quality'.
    """
    scored_candidates = []

    for cand in candidates:
        # Taste Score (normalized roughly to 0-1)
        # Convert list of WeightedTag to dict if necessary
        tags = cand.get('taste_tags', {})
        t_score = taste_score(tags, taste_vector, dials)

        # Normalize t_score (heuristic max ~100)
        t_score_norm = min(1.0, t_score / 100.0)

        # Vector Similarity
        v_score = 0.0
        if query_embedding and cand.get('embedding'):
            emb = cand['embedding']
            # Cosine similarity
            dot = sum(x*y for x, y in zip(query_embedding, emb, strict=True))
            norm_a = math.sqrt(sum(x*x for x in query_embedding))
            norm_b = math.sqrt(sum(x*x for x in emb))
            if norm_a > 0 and norm_b > 0:
                v_score = dot / (norm_a * norm_b)

        # Base Quality
        q_score = cand.get('base_quality', 0.5)

        final_score = (w_vec * v_score) + (w_taste * t_score_norm) + (w_quality * q_score)

        scored_candidates.append(Scored(id=cand['id'], entity=cand['entity'], score=final_score))

    scored_candidates.sort(key=lambda x: x.score, reverse=True)
    return scored_candidates

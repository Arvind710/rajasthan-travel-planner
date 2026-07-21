"""Semantic query construction (product item #1, second half).

Two jobs, both about turning a traveller's fuzzy intent into something the
retrieval layer can reason with instead of collapsing to a uniform taste
vector:

* `build_semantic_query` renders one grounded natural-language sentence per
  domain -- "what this trip is really after". It feeds *two* consumers: the
  confidence-gated reranker's rubric (live today, fixture-safe because the
  reranker no-ops in replay) and the embedding query below.
* `query_embedding_for` embeds that sentence into the same 384-dim space the
  KB rows are (or will be) embedded in, so `dal.scoring.hybrid_rank`'s
  `v_score` arm -- dead until now, since every call site passed
  `query_embedding=None` -- can finally contribute. It returns `None` unless
  `ENABLE_SEMANTIC_RANKING` is on, so the model is never loaded and nothing
  changes by default.
"""

from __future__ import annotations

import logging

from app.dal.scoring import Dials
from app.settings import settings

logger = logging.getLogger(__name__)


def build_semantic_query(
    domain: str,
    *,
    taste_vector: dict[str, float],
    dials: Dials,
    budget_style: str | None = None,
    dietary: list[str] | None = None,
    street_adventurousness: int | None = None,
) -> str:
    """One grounded sentence describing the traveller for `domain` ranking.
    Only reflects stated profile signal -- never invents a preference."""
    top_interests = [t for t, w in sorted(taste_vector.items(), key=lambda kv: -kv[1])[:4] if w > 0]
    interests = ", ".join(top_interests) if top_interests else "no strong stated preference"
    parts = [f"A traveller interested in {interests} looking for {domain} in Rajasthan."]
    if budget_style:
        parts.append(f"Budget style: {budget_style}.")
    if dietary:
        parts.append(f"Dietary needs (already hard-filtered, every option complies): {', '.join(dietary)}.")
    if street_adventurousness is not None:
        parts.append(f"Street-food adventurousness: {street_adventurousness}/5.")
    parts.append(
        f"Style dials (0-10): luxury<->authenticity={dials.luxury_authenticity:.0f}, "
        f"iconic<->offbeat={dials.iconic_offbeat:.0f}, crowd tolerance={dials.crowd_tolerance:.0f}."
    )
    return " ".join(parts)


def query_embedding_for(text: str) -> list[float] | None:
    """Embed `text` for the `v_score` arm -- but only when semantic ranking is
    enabled. Returns `None` otherwise (the default), so `hybrid_rank` is
    unchanged and the embedding model is never loaded. Any embedding failure
    degrades to `None` rather than breaking a plan."""
    if not settings.ENABLE_SEMANTIC_RANKING or not text:
        return None
    try:
        from app.dal.embeddings import embed_batch

        return embed_batch([text])[0]
    except Exception:  # noqa: BLE001 -- ranking must never break on an embedding hiccup
        logger.warning("query embedding failed; falling back to taste-only ranking", exc_info=True)
        return None

"""Confidence-gated LLM reranker (product item #1: put the LLM's reasoning at
the one place the deterministic arithmetic fails common sense, and nowhere
else).

The section agents recall real KB rows and score them with a fixed weighted
sum (`app.dal.scoring.hybrid_rank`). When the top row clearly dominates, that
arithmetic is fine and cheap -- we keep it and spend no tokens. But when the
top few scores are effectively tied (the vague-prompt / uniform-taste-vector
case that used to route everyone to one city), the winner is a coin-flip the
LLM can break by reasoning over the actual rows.

This module is that gate. It is:

* **Deterministic-first** -- a group whose top candidate beats #2 by at least
  `margin` is returned in the original order, untouched, with no LLM call.
* **Batched** -- every *ambiguous* group across the whole section is folded
  into ONE LLM call, never one call per group (the budget/latency guardrail).
* **Grounded** -- the model may only REORDER candidate ids it was handed. Any
  id or group key it invents is dropped; anything it omits is appended in the
  original deterministic order; a `pinned_prefix` (a hard preference already
  resolved deterministically, e.g. a solo-female neighbourhood-vetted stay) is
  never demoted -- only the tail after it is reordered.

Domain-agnostic on purpose: stays wires it first, food/experiences reuse it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.agents.schemas import RerankResult
from app.llm.types import ModelTier

logger = logging.getLogger(__name__)

# hybrid_rank scores live in roughly [0, 1]. Below this top-1-vs-top-2 gap the
# ranking is effectively a tie and worth an LLM opinion; at or above it the
# deterministic winner stands. Tuned so the golden scenarios (which have clear
# winners) stay on the deterministic path -- see tests/test_rerank.py.
DEFAULT_MARGIN = 0.06
# Only the top-N tail candidates are ever shown to the model (keeps the batched
# payload small and the decision focused on the genuinely competitive rows).
DEFAULT_TOP_N = 5
# Fewer than this many rerankable candidates => nothing meaningful to reorder.
MIN_CANDIDATES = 3


class _Gateway(Protocol):
    async def call(
        self,
        *,
        agent: str,
        prompt_id: str,
        payload: dict[str, Any],
        output_schema: type,
        tier: ModelTier,
        max_output_tokens: int,
        trip_id: str,
    ) -> Any: ...


@dataclass
class RerankCandidate:
    id: str
    score: float  # deterministic hybrid_rank score, used only for the gate + fallback order
    facts: dict[str, Any]  # compact, already-grounded fields for the model to reason over


@dataclass
class RerankGroup:
    key: str  # opaque, echoed back by the model (e.g. a city name)
    label: str  # human-readable context shown to the model
    candidates: list[RerankCandidate]  # in deterministic-score order (best first)
    pinned_prefix: int = 0  # first N candidates are hard-preference-locked; never reordered


@dataclass
class RerankOutcome:
    order_by_key: dict[str, list[str]]  # group key -> full ordered candidate ids
    used_llm: bool
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasons: dict[str, dict[str, str]] = field(default_factory=dict)  # key -> {id: reason}

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


def _rerankable_tail(group: RerankGroup) -> list[RerankCandidate]:
    return group.candidates[group.pinned_prefix :]


def is_ambiguous(
    group: RerankGroup,
    *,
    margin: float = DEFAULT_MARGIN,
    min_candidates: int = MIN_CANDIDATES,
) -> bool:
    """A group is worth an LLM opinion when its rerankable tail has at least a
    few candidates AND its top two are within `margin` of each other. A tiny
    or zero gap is exactly the uniform-taste-vector failure mode."""
    tail = _rerankable_tail(group)
    if len(tail) < min_candidates:
        return False
    return (tail[0].score - tail[1].score) < margin


def _deterministic_order(group: RerankGroup) -> list[str]:
    return [c.id for c in group.candidates]


def _apply_llm_ranking(group: RerankGroup, ranked_ids: list[str], top_n: int) -> list[str]:
    """Rebuild a full, grounded order for one group from the model's ranking of
    its tail. Pinned prefix first (untouched), then the model's order over the
    ids it was actually shown, then anything it dropped -- all deterministic."""
    pinned = [c.id for c in group.candidates[: group.pinned_prefix]]
    tail = _rerankable_tail(group)
    shown_ids = {c.id for c in tail[:top_n]}
    tail_deterministic = [c.id for c in tail]

    seen: set[str] = set(pinned)
    ordered_tail: list[str] = []
    for cid in ranked_ids:
        if cid in shown_ids and cid not in seen:  # grounding: only ids we actually showed
            ordered_tail.append(cid)
            seen.add(cid)
    # Anything shown-but-omitted, then anything beyond top_n, in deterministic order.
    for cid in tail_deterministic:
        if cid not in seen:
            ordered_tail.append(cid)
            seen.add(cid)
    return pinned + ordered_tail


async def rerank_groups(
    gateway: _Gateway,
    *,
    agent: str,
    trip_id: str,
    groups: list[RerankGroup],
    rubric: str,
    tier: ModelTier = ModelTier.GROQ_70B,
    max_output_tokens: int = 900,
    top_n: int = DEFAULT_TOP_N,
    margin: float = DEFAULT_MARGIN,
) -> RerankOutcome:
    """Return a full ordered id list for EVERY input group.

    Groups with a clear deterministic winner pass through untouched (no LLM).
    Ambiguous groups are batched into a single `<agent>/rerank` call and
    reordered under the grounding rules above. If the call fails for any
    reason, every group falls back to its deterministic order -- reranking is
    an enhancement, never a dependency.
    """
    order_by_key: dict[str, list[str]] = {g.key: _deterministic_order(g) for g in groups}
    ambiguous = [g for g in groups if is_ambiguous(g, margin=margin)]
    if not ambiguous:
        return RerankOutcome(order_by_key=order_by_key, used_llm=False)

    payload = {
        "rubric": rubric,
        "groups": [
            {
                "key": g.key,
                "label": g.label,
                "candidates": [{"id": c.id, "facts": c.facts} for c in _rerankable_tail(g)[:top_n]],
            }
            for g in ambiguous
        ],
    }

    try:
        result = await gateway.call(
            agent=agent,
            prompt_id="rerank",
            payload=payload,
            output_schema=RerankResult,
            tier=tier,
            max_output_tokens=max_output_tokens,
            trip_id=trip_id,
        )
    except Exception:  # noqa: BLE001 -- reranking must never break the section
        logger.warning("rerank call failed for agent=%s trip=%s; using deterministic order", agent, trip_id, exc_info=True)
        return RerankOutcome(order_by_key=order_by_key, used_llm=False)

    data: RerankResult = result.data
    by_key = {g.key: g for g in ambiguous}
    reasons: dict[str, dict[str, str]] = {}
    for group_result in data.groups:
        group = by_key.get(group_result.key)  # grounding: ignore keys we didn't send
        if group is None:
            continue
        ranked_ids = [r.id for r in group_result.ranking]
        order_by_key[group.key] = _apply_llm_ranking(group, ranked_ids, top_n)
        shown = {c.id for c in _rerankable_tail(group)[:top_n]}
        reasons[group.key] = {r.id: r.reason for r in group_result.ranking if r.id in shown and r.reason}

    return RerankOutcome(
        order_by_key=order_by_key,
        used_llm=True,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        reasons=reasons,
    )

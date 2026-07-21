"""Unit tests for the confidence-gated reranker (app/agents/rerank.py, item #1).

Pure logic + a fake gateway -- no DB, no fixtures. Covers the three behaviours
the design promises: the gate skips clear winners (no LLM), fires on ties, and
grounds the model's output (drops invented ids/keys, preserves pinned prefixes,
appends omissions deterministically).
"""

from dataclasses import dataclass
from typing import Any

import pytest

from app.agents import rerank
from app.agents.rerank import RerankCandidate, RerankGroup, rerank_groups
from app.agents.schemas import RankedCandidate, RerankGroupResult, RerankResult


@dataclass
class _FakeResult:
    data: RerankResult
    prompt_tokens: int = 10
    completion_tokens: int = 20


class _FakeGateway:
    """Records the one call it receives and returns a canned RerankResult."""

    def __init__(self, result: RerankResult | Exception):
        self._result = result
        self.calls: list[dict[str, Any]] = []

    async def call(self, **kwargs: Any) -> _FakeResult:
        self.calls.append(kwargs)
        if isinstance(self._result, Exception):
            raise self._result
        return _FakeResult(data=self._result)


def _cand(cid: str, score: float) -> RerankCandidate:
    return RerankCandidate(id=cid, score=score, facts={"name": cid})


def _group(key: str, scored: list[tuple[str, float]], pinned_prefix: int = 0) -> RerankGroup:
    return RerankGroup(
        key=key,
        label=key,
        candidates=[_cand(cid, s) for cid, s in scored],
        pinned_prefix=pinned_prefix,
    )


@pytest.mark.asyncio
async def test_clear_winner_skips_llm():
    # top beats #2 by 0.3 >> DEFAULT_MARGIN -> deterministic, no call.
    gw = _FakeGateway(RerankResult(groups=[]))
    group = _group("Udaipur", [("a", 0.9), ("b", 0.6), ("c", 0.5)])
    outcome = await rerank_groups(gw, agent="stays", trip_id="t1", groups=[group], rubric="r")

    assert outcome.used_llm is False
    assert gw.calls == []
    assert outcome.order_by_key["Udaipur"] == ["a", "b", "c"]


@pytest.mark.asyncio
async def test_tie_fires_llm_and_reorders():
    # top two within 0.01 < margin, >=3 candidates -> ambiguous.
    canned = RerankResult(
        groups=[RerankGroupResult(key="Bundi", ranking=[RankedCandidate(id="c", reason="best fit"), RankedCandidate(id="a")])]
    )
    gw = _FakeGateway(canned)
    group = _group("Bundi", [("a", 0.41), ("b", 0.41), ("c", 0.40)])
    outcome = await rerank_groups(gw, agent="stays", trip_id="t1", groups=[group], rubric="r")

    assert outcome.used_llm is True
    assert len(gw.calls) == 1
    assert gw.calls[0]["prompt_id"] == "rerank"
    # LLM put c first, then a; b (omitted) appended in deterministic order.
    assert outcome.order_by_key["Bundi"] == ["c", "a", "b"]
    assert outcome.reasons["Bundi"]["c"] == "best fit"


@pytest.mark.asyncio
async def test_too_few_candidates_never_fires():
    gw = _FakeGateway(RerankResult(groups=[]))
    group = _group("Jaipur", [("a", 0.40), ("b", 0.40)])  # tie but only 2 candidates
    outcome = await rerank_groups(gw, agent="stays", trip_id="t1", groups=[group], rubric="r")

    assert outcome.used_llm is False
    assert gw.calls == []
    assert outcome.order_by_key["Jaipur"] == ["a", "b"]


@pytest.mark.asyncio
async def test_invented_id_is_dropped():
    canned = RerankResult(
        groups=[RerankGroupResult(key="Bundi", ranking=[RankedCandidate(id="ghost"), RankedCandidate(id="c"), RankedCandidate(id="a")])]
    )
    gw = _FakeGateway(canned)
    group = _group("Bundi", [("a", 0.41), ("b", 0.41), ("c", 0.40)])
    outcome = await rerank_groups(gw, agent="stays", trip_id="t1", groups=[group], rubric="r")

    # "ghost" was never a candidate -> dropped; order is c, a, then omitted b.
    assert outcome.order_by_key["Bundi"] == ["c", "a", "b"]


@pytest.mark.asyncio
async def test_invented_group_key_is_ignored():
    canned = RerankResult(groups=[RerankGroupResult(key="Atlantis", ranking=[RankedCandidate(id="c")])])
    gw = _FakeGateway(canned)
    group = _group("Bundi", [("a", 0.41), ("b", 0.41), ("c", 0.40)])
    outcome = await rerank_groups(gw, agent="stays", trip_id="t1", groups=[group], rubric="r")

    # Unknown key ignored -> Bundi keeps its deterministic order.
    assert outcome.order_by_key["Bundi"] == ["a", "b", "c"]


@pytest.mark.asyncio
async def test_pinned_prefix_never_demoted():
    # "a" is pinned (e.g. solo-female vetted). Even if the model tries to rank
    # it below others, it stays first; only the tail b/c/d is reordered.
    canned = RerankResult(
        groups=[RerankGroupResult(key="Jodhpur", ranking=[RankedCandidate(id="d"), RankedCandidate(id="b"), RankedCandidate(id="c")])]
    )
    gw = _FakeGateway(canned)
    group = _group("Jodhpur", [("a", 0.9), ("b", 0.41), ("c", 0.41), ("d", 0.40)], pinned_prefix=1)
    outcome = await rerank_groups(gw, agent="stays", trip_id="t1", groups=[group], rubric="r")

    assert outcome.used_llm is True
    assert outcome.order_by_key["Jodhpur"][0] == "a"  # pinned stays on top
    assert outcome.order_by_key["Jodhpur"] == ["a", "d", "b", "c"]


@pytest.mark.asyncio
async def test_llm_failure_falls_back_to_deterministic():
    gw = _FakeGateway(RuntimeError("provider down"))
    group = _group("Bundi", [("a", 0.41), ("b", 0.41), ("c", 0.40)])
    outcome = await rerank_groups(gw, agent="stays", trip_id="t1", groups=[group], rubric="r")

    assert outcome.used_llm is False
    assert outcome.order_by_key["Bundi"] == ["a", "b", "c"]


@pytest.mark.asyncio
async def test_only_ambiguous_groups_are_sent():
    # One clear, one tie -> exactly one group in the batched payload.
    canned = RerankResult(groups=[RerankGroupResult(key="Bundi", ranking=[RankedCandidate(id="c")])])
    gw = _FakeGateway(canned)
    clear = _group("Udaipur", [("x", 0.9), ("y", 0.5), ("z", 0.4)])
    tie = _group("Bundi", [("a", 0.41), ("b", 0.41), ("c", 0.40)])
    outcome = await rerank_groups(gw, agent="stays", trip_id="t1", groups=[clear, tie], rubric="r")

    assert outcome.used_llm is True
    sent_keys = [g["key"] for g in gw.calls[0]["payload"]["groups"]]
    assert sent_keys == ["Bundi"]
    assert outcome.order_by_key["Udaipur"] == ["x", "y", "z"]  # untouched


def test_is_ambiguous_boundary():
    # Exactly at the margin is NOT ambiguous (strict <).
    at_margin = _group("g", [("a", 0.40 + rerank.DEFAULT_MARGIN), ("b", 0.40), ("c", 0.39)])
    assert rerank.is_ambiguous(at_margin) is False
    just_under = _group("g", [("a", 0.40 + rerank.DEFAULT_MARGIN - 0.001), ("b", 0.40), ("c", 0.39)])
    assert rerank.is_ambiguous(just_under) is True

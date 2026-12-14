"""AnthropicAdapter: response handling, without network (fake SDK client)."""

from types import SimpleNamespace

import pytest

from app.llm.adapters.anthropic_adapter import (
    THINKING_HEADROOM_TOKENS,
    AnthropicAdapter,
    _strip_fences,
)
from app.llm.config import MODEL_NAMES, configure_provider, estimate_cost
from app.llm.types import LLMLengthError, LLMProviderError, ModelTier


class _FakeMessages:
    def __init__(self, resp):
        self.resp = resp
        self.kwargs = None

    async def create(self, **kwargs):
        self.kwargs = kwargs
        return self.resp


def _resp(blocks, stop_reason="end_turn", inp=100, out=20, cache_read=0):
    return SimpleNamespace(
        content=blocks,
        stop_reason=stop_reason,
        usage=SimpleNamespace(
            input_tokens=inp, output_tokens=out, cache_read_input_tokens=cache_read, cache_creation_input_tokens=0
        ),
    )


def _adapter(resp):
    a = AnthropicAdapter(api_key="test-key")
    fake = _FakeMessages(resp)
    a._client = SimpleNamespace(messages=fake)
    return a, fake


@pytest.mark.asyncio
async def test_reads_text_blocks_by_type_and_skips_thinking():
    a, fake = _adapter(
        _resp([SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text='{"ok": true}')])
    )
    r = await a.complete(system=None, user="u", model="claude-haiku-5-5", max_tokens=500)
    assert r.text == '{"ok": true}'
    assert r.prompt_tokens == 100 and r.completion_tokens == 20
    # Headroom for adaptive thinking; no sampling params (400 on Haiku 5.5).
    assert fake.kwargs["max_tokens"] == 500 + THINKING_HEADROOM_TOKENS
    assert "temperature" not in fake.kwargs
    assert fake.kwargs["messages"][-1]["role"] == "user"  # no assistant prefill


@pytest.mark.asyncio
async def test_cache_reads_count_as_prompt_tokens():
    a, _ = _adapter(_resp([SimpleNamespace(type="text", text="{}")], inp=10, cache_read=90))
    r = await a.complete(system="s", user="u", model="m", max_tokens=10)
    assert r.prompt_tokens == 100


@pytest.mark.asyncio
async def test_max_tokens_stop_raises_length_error():
    a, _ = _adapter(_resp([SimpleNamespace(type="text", text='{"a":')], stop_reason="max_tokens"))
    with pytest.raises(LLMLengthError):
        await a.complete(system=None, user="u", model="m", max_tokens=10)


@pytest.mark.asyncio
async def test_refusal_raises_provider_error():
    a, _ = _adapter(_resp([], stop_reason="refusal"))
    with pytest.raises(LLMProviderError):
        await a.complete(system=None, user="u", model="m", max_tokens=10)


def test_strip_fences():
    assert _strip_fences('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert _strip_fences('{"a": 1}') == '{"a": 1}'


def test_configure_provider_points_every_tier_at_claude():
    from app.llm import config

    dicts = [config.MODEL_NAMES, config.PROVIDER_OF, config.LIMITS, config.COST_PER_M_INPUT, config.COST_PER_M_OUTPUT]
    saved = [dict(d) for d in dicts]
    try:
        configure_provider("anthropic", "claude-haiku-5-5")
        assert all(MODEL_NAMES[t] == "claude-haiku-5-5" for t in ModelTier)
        # 1M in + 1M out on Haiku 5.5 = $0.10 + $0.50
        assert estimate_cost(ModelTier.GROQ_70B, 1_000_000, 1_000_000) == pytest.approx(0.60)
    finally:
        for d, s_ in zip(dicts, saved, strict=True):
            d.clear()
            d.update(s_)

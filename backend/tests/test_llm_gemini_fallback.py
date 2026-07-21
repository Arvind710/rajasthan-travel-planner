"""Groq -> Gemini fallback (live mode only): a BudgetExhausted or provider
error on a Groq tier reroutes the same call to GEMINI_FLASH when (and only
when) a fallback mapping is configured. Replay/record must never fall back --
fixtures are keyed by the requested tier.
"""

import pytest

from app.llm.adapters.base import AdapterResult
from app.llm.budgeter import TokenBudgeter
from app.llm.client import LLMGateway
from app.llm.config import LIMITS, ProviderLimits
from app.llm.counter_store import InMemoryCounterStore
from app.llm.fixtures import FixtureStore
from app.llm.stub_schemas import StubEchoResult
from app.llm.types import BudgetExhausted, LLMProviderError, ModelTier


class GoodAdapter:
    def __init__(self, note: str) -> None:
        self.note = note
        self.calls = 0

    async def complete(self, *, system, user, model, max_tokens) -> AdapterResult:
        self.calls += 1
        return AdapterResult(text=f'{{"note": "{self.note}", "ok": true}}', prompt_tokens=10, completion_tokens=5)


class DownAdapter:
    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, *, system, user, model, max_tokens) -> AdapterResult:
        self.calls += 1
        raise LLMProviderError("simulated groq outage")


_EXHAUSTED_LIMITS = ProviderLimits(rpm=28, tpm=11_000, rpd=0, tpd=0)  # any call exceeds the day


def _make_gateway(
    tmp_path,
    *,
    mode: str,
    groq_adapter,
    gemini_adapter,
    groq_limits: ProviderLimits,
    with_fallback: bool = True,
) -> LLMGateway:
    return LLMGateway(
        mode=mode,
        adapter_factories={
            ModelTier.GROQ_70B: lambda: groq_adapter,
            ModelTier.GEMINI_FLASH: lambda: gemini_adapter,
        },
        budgeters={
            ModelTier.GROQ_70B: TokenBudgeter("groq-70b", groq_limits, InMemoryCounterStore()),
            ModelTier.GEMINI_FLASH: TokenBudgeter(
                "gemini-flash", LIMITS[ModelTier.GEMINI_FLASH], InMemoryCounterStore()
            ),
        },
        fixture_store=FixtureStore(tmp_path),
        log_call=None,
        fallback_tiers={ModelTier.GROQ_70B: ModelTier.GEMINI_FLASH} if with_fallback else None,
    )


async def _call(gw: LLMGateway):
    return await gw.call(
        agent="intake",
        prompt_id="stub",
        payload={"state": "INTAKE"},
        output_schema=StubEchoResult,
        tier=ModelTier.GROQ_70B,
        max_output_tokens=100,
    )


@pytest.mark.phase3
@pytest.mark.asyncio
async def test_budget_exhausted_falls_back_to_gemini(tmp_path):
    groq, gemini = GoodAdapter("groq"), GoodAdapter("gemini")
    gw = _make_gateway(
        tmp_path, mode="live", groq_adapter=groq, gemini_adapter=gemini, groq_limits=_EXHAUSTED_LIMITS
    )
    result = await _call(gw)
    assert groq.calls == 0  # exhausted before the adapter was ever reached
    assert gemini.calls == 1
    assert result.tier == ModelTier.GEMINI_FLASH
    assert result.model == "gemini-3.1-flash-lite"
    assert result.data.note == "gemini"


@pytest.mark.phase3
@pytest.mark.asyncio
async def test_provider_error_falls_back_to_gemini(tmp_path):
    groq, gemini = DownAdapter(), GoodAdapter("gemini")
    gw = _make_gateway(
        tmp_path, mode="live", groq_adapter=groq, gemini_adapter=gemini,
        groq_limits=LIMITS[ModelTier.GROQ_70B],
    )
    result = await _call(gw)
    assert groq.calls == 1
    assert gemini.calls == 1
    assert result.tier == ModelTier.GEMINI_FLASH


@pytest.mark.phase3
@pytest.mark.asyncio
async def test_no_fallback_configured_keeps_designed_pause_semantics(tmp_path):
    """Without a Gemini key, BudgetExhausted must propagate unchanged -- the
    engine's pause-until-daily-reset behavior (EC-F-15) depends on it."""
    groq, gemini = GoodAdapter("groq"), GoodAdapter("gemini")
    gw = _make_gateway(
        tmp_path, mode="live", groq_adapter=groq, gemini_adapter=gemini,
        groq_limits=_EXHAUSTED_LIMITS, with_fallback=False,
    )
    with pytest.raises(BudgetExhausted):
        await _call(gw)
    assert gemini.calls == 0


@pytest.mark.phase3
@pytest.mark.asyncio
async def test_record_mode_never_falls_back(tmp_path):
    """Fixtures are keyed by the requested tier; a fallback in record mode
    would silently record Gemini output under a Groq key."""
    groq, gemini = DownAdapter(), GoodAdapter("gemini")
    gw = _make_gateway(
        tmp_path, mode="record", groq_adapter=groq, gemini_adapter=gemini,
        groq_limits=LIMITS[ModelTier.GROQ_70B],
    )
    with pytest.raises(LLMProviderError):
        await _call(gw)
    assert gemini.calls == 0

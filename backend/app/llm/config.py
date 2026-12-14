from dataclasses import dataclass

from app.llm.types import ModelTier


@dataclass(frozen=True)
class ProviderLimits:
    """Soft caps, deliberately set just under the real free-tier ceilings."""

    rpm: int
    tpm: int
    rpd: int
    tpd: int


# Groq free tier (llama-3.3-70b-versatile): 30 RPM / 1K RPD / 12K TPM / 100K TPD (real).
# We pace to soft caps below that so we never actually hit a 429.
LIMITS: dict[ModelTier, ProviderLimits] = {
    ModelTier.GROQ_70B: ProviderLimits(rpm=28, tpm=11_000, rpd=950, tpd=95_000),
    # llama-3.1-8b-instant carries a separate, larger free quota on Groq.
    ModelTier.GROQ_8B: ProviderLimits(rpm=28, tpm=20_000, rpd=14_000, tpd=500_000),
    # OpenAI gpt-4o-mini: the real constraint is the $5 budget, not rate limits.
    ModelTier.OPENAI_MINI: ProviderLimits(rpm=500, tpm=200_000, rpd=10_000, tpd=2_000_000),
    # Google AI Studio free tier. NOTE (verified live 2026-07-21): the
    # 2.0-era models now return 429 `limit: 0` on free keys -- free quota
    # only exists on current models; gemini-3.1-flash-lite is pinned (not
    # `-latest`, which can silently become a thinking model whose reasoning
    # tokens blow our max_output_tokens sizing). TPD is not a published
    # Gemini limit; the generous soft cap below exists only so the
    # budgeter's daily accounting still works.
    ModelTier.GEMINI_FLASH: ProviderLimits(rpm=12, tpm=800_000, rpd=900, tpd=8_000_000),
}

MODEL_NAMES: dict[ModelTier, str] = {
    ModelTier.GROQ_70B: "llama-3.3-70b-versatile",
    ModelTier.GROQ_8B: "llama-3.1-8b-instant",
    ModelTier.OPENAI_MINI: "gpt-4o-mini",
    ModelTier.GEMINI_FLASH: "gemini-3.1-flash-lite",
}

PROVIDER_OF: dict[ModelTier, str] = {
    ModelTier.GROQ_70B: "groq-70b",
    ModelTier.GROQ_8B: "groq-8b",
    ModelTier.OPENAI_MINI: "openai-mini",
    ModelTier.GEMINI_FLASH: "gemini-flash",
}

# USD per 1M tokens. Groq free tier is $0.
COST_PER_M_INPUT: dict[ModelTier, float] = {
    ModelTier.GROQ_70B: 0.0,
    ModelTier.GROQ_8B: 0.0,
    ModelTier.OPENAI_MINI: 0.15,
    ModelTier.GEMINI_FLASH: 0.0,
}
COST_PER_M_OUTPUT: dict[ModelTier, float] = {
    ModelTier.GROQ_70B: 0.0,
    ModelTier.GROQ_8B: 0.0,
    ModelTier.OPENAI_MINI: 0.60,
    ModelTier.GEMINI_FLASH: 0.0,
}


# Claude pricing, USD per 1M tokens (prompts <= 100K tokens; ours are far below).
CLAUDE_PRICES: dict[str, tuple[float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
}
# Paid API: no free-tier quotas to pace against. Soft caps stay only so the
# budgeter's accounting keeps working; spend is bounded per trip instead.
CLAUDE_LIMITS = ProviderLimits(rpm=400, tpm=2_000_000, rpd=50_000, tpd=200_000_000)


def configure_provider(provider: str, claude_model: str) -> None:
    """Point every logical tier at the configured provider. Called once by the
    default-gateway builder. Tier *names* are unchanged on purpose: replay
    fixtures are keyed by tier name, so they stay valid across providers."""
    if provider != "anthropic":
        return
    price_in, price_out = CLAUDE_PRICES.get(claude_model, CLAUDE_PRICES["claude-haiku-5-5"])
    for tier in ModelTier:
        MODEL_NAMES[tier] = claude_model
        PROVIDER_OF[tier] = "anthropic"
        LIMITS[tier] = CLAUDE_LIMITS
        COST_PER_M_INPUT[tier] = price_in
        COST_PER_M_OUTPUT[tier] = price_out


# EC-A-06: gateway-level input cap, independent of any one provider's context
# window -- deliberately conservative so truncation kicks in well before a
# real provider would ever reject the request.
MAX_INPUT_TOKENS = 6000


def estimate_cost(tier: ModelTier, prompt_tokens: int, completion_tokens: int) -> float:
    return (
        prompt_tokens * COST_PER_M_INPUT[tier] / 1_000_000
        + completion_tokens * COST_PER_M_OUTPUT[tier] / 1_000_000
    )

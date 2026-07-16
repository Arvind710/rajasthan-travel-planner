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
}

MODEL_NAMES: dict[ModelTier, str] = {
    ModelTier.GROQ_70B: "llama-3.3-70b-versatile",
    ModelTier.GROQ_8B: "llama-3.1-8b-instant",
    ModelTier.OPENAI_MINI: "gpt-4o-mini",
}

PROVIDER_OF: dict[ModelTier, str] = {
    ModelTier.GROQ_70B: "groq-70b",
    ModelTier.GROQ_8B: "groq-8b",
    ModelTier.OPENAI_MINI: "openai-mini",
}

# USD per 1M tokens. Groq free tier is $0.
COST_PER_M_INPUT: dict[ModelTier, float] = {
    ModelTier.GROQ_70B: 0.0,
    ModelTier.GROQ_8B: 0.0,
    ModelTier.OPENAI_MINI: 0.15,
}
COST_PER_M_OUTPUT: dict[ModelTier, float] = {
    ModelTier.GROQ_70B: 0.0,
    ModelTier.GROQ_8B: 0.0,
    ModelTier.OPENAI_MINI: 0.60,
}


# EC-A-06: gateway-level input cap, independent of any one provider's context
# window -- deliberately conservative so truncation kicks in well before a
# real provider would ever reject the request.
MAX_INPUT_TOKENS = 6000


def estimate_cost(tier: ModelTier, prompt_tokens: int, completion_tokens: int) -> float:
    return (
        prompt_tokens * COST_PER_M_INPUT[tier] / 1_000_000
        + completion_tokens * COST_PER_M_OUTPUT[tier] / 1_000_000
    )

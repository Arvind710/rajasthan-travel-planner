from datetime import datetime
from enum import Enum
from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class ModelTier(str, Enum):
    GROQ_70B = "GROQ_70B"
    GROQ_8B = "GROQ_8B"
    OPENAI_MINI = "OPENAI_MINI"
    # Fallback tier for the Groq tiers (live mode only): Groq's free daily
    # quota is small enough that real traffic exhausts it mid-day, and its
    # free-tier latency spikes read as provider trouble. Google AI Studio's
    # free tier (see MODEL_NAMES for the pinned model) is the escape hatch.
    GEMINI_FLASH = "GEMINI_FLASH"


class LLMResult(BaseModel, Generic[T]):
    data: T
    model: str
    tier: ModelTier
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    cost: float | None = None
    fixture_hit: bool = False
    repaired: bool = False
    truncated: bool = False
    compacted: bool = False


class LLMError(Exception):
    """Base class for all gateway errors."""


class LLMSchemaError(LLMError):
    """Adapter output failed schema validation even after one repair attempt."""


class FixtureMissing(LLMError):
    """LLM_MODE=replay and no recorded fixture exists for this call."""


class BudgetExhausted(LLMError):
    """A daily (RPD/TPD) cap would be exceeded by this call."""

    def __init__(self, message: str, reset_at: datetime | None = None) -> None:
        super().__init__(message)
        self.reset_at = reset_at


class LLMProviderError(LLMError):
    """The upstream provider errored or is unreachable."""


class LLMLengthError(LLMError):
    """The provider truncated or rejected the response for exceeding a length
    limit -- the token estimator undercounted. Distinct from LLMSchemaError
    (which is about invalid JSON, not size)."""

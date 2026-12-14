import json
import logging
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from app.llm import prompts
from app.llm.adapters.base import Adapter, AdapterResult
from app.llm.budgeter import TokenBudgeter
from app.llm.config import MAX_INPUT_TOKENS, estimate_cost
from app.llm.fixtures import FixtureStore, fixture_key
from app.llm.tokens import estimate_tokens, truncate_to_token_cap
from app.llm.types import (
    BudgetExhausted,
    FixtureMissing,
    LLMLengthError,
    LLMProviderError,
    LLMResult,
    LLMSchemaError,
    ModelTier,
)

T = TypeVar("T", bound=BaseModel)

logger = logging.getLogger(__name__)

LogCallFn = Callable[..., Awaitable[None]]


def _validate(text: str, output_schema: type[T]) -> T:
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"invalid JSON: {e}") from e
    return output_schema.model_validate(obj)


AcquireFn = Callable[[int], Awaitable[None]]


async def _complete_with_repair(
    adapter: Adapter,
    user_prompt: str,
    output_schema: type[T],
    model: str,
    max_output_tokens: int,
    acquire: AcquireFn | None = None,
) -> tuple[T, AdapterResult, bool]:
    result = await adapter.complete(system=None, user=user_prompt, model=model, max_tokens=max_output_tokens)
    try:
        return _validate(result.text, output_schema), result, False
    except (ValueError, ValidationError) as first_error:
        repair_prompt = (
            f"{user_prompt}\n\n---\n"
            f"Your previous response was invalid: {first_error}\n"
            "Respond again with ONLY a single valid JSON object matching the required schema. "
            "No prose, no markdown fences."
        )
        # INV-5: the repair attempt is a second real provider request -- it
        # must pass through the budgeter like the first one, or repair storms
        # silently exceed the RPM/TPM/daily caps.
        if acquire is not None:
            await acquire(estimate_tokens(repair_prompt) + max_output_tokens)
        result2 = await adapter.complete(
            system=None, user=repair_prompt, model=model, max_tokens=max_output_tokens
        )
        try:
            parsed2 = _validate(result2.text, output_schema)
        except (ValueError, ValidationError) as second_error:
            raise LLMSchemaError(
                f"schema validation failed twice: first={first_error!r} second={second_error!r}"
            ) from second_error
        merged = AdapterResult(
            text=result2.text,
            prompt_tokens=result.prompt_tokens + result2.prompt_tokens,
            completion_tokens=result.completion_tokens + result2.completion_tokens,
        )
        return parsed2, merged, True


async def _complete_with_compaction(
    adapter: Adapter,
    user_prompt: str,
    output_schema: type[T],
    model: str,
    max_output_tokens: int,
    acquire: AcquireFn | None = None,
) -> tuple[T, AdapterResult, bool, bool]:
    """EC-F-14: the token estimator is a heuristic and can undercount, so the
    provider itself may reject/truncate for length. One compaction retry
    (fewer output tokens requested, a terser instruction) before giving up."""
    try:
        data, result, repaired = await _complete_with_repair(
            adapter, user_prompt, output_schema, model, max_output_tokens, acquire
        )
        return data, result, repaired, False
    except LLMLengthError as first:
        logger.warning(
            "llm_length_error: estimator undercounted for model=%s max_output_tokens=%d; "
            "retrying once with a compacted request",
            model,
            max_output_tokens,
        )
        compacted_prompt = (
            f"{user_prompt}\n\n---\n"
            "Your previous response exceeded the length limit. Respond again, "
            "MUCH more concisely -- fewer items/candidates, shorter prose -- "
            "while still matching the required JSON schema."
        )
        compacted_max_tokens = max(max_output_tokens // 2, 32)
        # INV-5: the compaction retry is another real request -- budget it too.
        if acquire is not None:
            await acquire(estimate_tokens(compacted_prompt) + compacted_max_tokens)
        try:
            data, result, repaired = await _complete_with_repair(
                adapter, compacted_prompt, output_schema, model, compacted_max_tokens, acquire
            )
            return data, result, repaired, True
        except LLMLengthError as second:
            raise LLMLengthError(
                f"length-exceeded twice even after compaction: first={first!r} second={second!r}"
            ) from second


class LLMGateway:
    def __init__(
        self,
        *,
        mode: str,
        adapter_factories: dict[ModelTier, Callable[[], Adapter]],
        budgeters: dict[ModelTier, TokenBudgeter],
        fixture_store: FixtureStore,
        log_call: LogCallFn | None = None,
        fallback_tiers: dict[ModelTier, ModelTier] | None = None,
    ) -> None:
        self.mode = mode
        self._adapter_factories = adapter_factories
        self._adapters: dict[ModelTier, Adapter] = {}
        self._budgeters = budgeters
        self._fixtures = fixture_store
        self._log_call = log_call
        # Live mode only: when a tier's daily budget is exhausted or its
        # provider errors, the same call is retried once on the mapped tier
        # (e.g. GROQ_70B -> GEMINI_FLASH). Replay/record never fall back --
        # fixtures are keyed by the requested tier and must stay that way.
        self._fallback_tiers = fallback_tiers or {}

    def _get_adapter(self, tier: ModelTier) -> Adapter:
        if tier not in self._adapters:
            self._adapters[tier] = self._adapter_factories[tier]()
        return self._adapters[tier]

    async def _complete_live(
        self,
        tier: ModelTier,
        rendered: str,
        output_schema: type[T],
        max_output_tokens: int,
        agent: str,
        prompt_id: str,
    ) -> tuple[T, AdapterResult, bool, bool, ModelTier]:
        """Budget + complete against `tier`, falling back once to its mapped
        fallback tier (live mode only) on BudgetExhausted/LLMProviderError.
        Returns the tier that actually served the call -- LLMResult.tier and
        the llm_calls row are the only observability into fallback frequency."""
        from app.llm.config import MODEL_NAMES

        tiers_to_try = [tier]
        fallback = self._fallback_tiers.get(tier)
        if fallback is not None and self.mode == "live":
            tiers_to_try.append(fallback)

        for i, attempt_tier in enumerate(tiers_to_try):
            try:
                budgeter = self._budgeters[attempt_tier]
                await budgeter.acquire(estimate_tokens(rendered) + max_output_tokens)
                adapter = self._get_adapter(attempt_tier)
                data, result, repaired, compacted = await _complete_with_compaction(
                    adapter, rendered, output_schema, MODEL_NAMES[attempt_tier],
                    max_output_tokens, acquire=budgeter.acquire,
                )
                return data, result, repaired, compacted, attempt_tier
            except (BudgetExhausted, LLMProviderError) as primary_error:
                if i == len(tiers_to_try) - 1:
                    raise
                logger.warning(
                    "llm tier %s unavailable (%s); falling back to %s for agent=%s prompt=%s",
                    attempt_tier.value, primary_error, tiers_to_try[i + 1].value, agent, prompt_id,
                )
        raise AssertionError("unreachable: tiers_to_try is never empty")

    async def call(
        self,
        *,
        agent: str,
        prompt_id: str,
        payload: dict,
        output_schema: type[T],
        tier: ModelTier,
        max_output_tokens: int,
        trip_id: str | None = None,
    ) -> LLMResult[T]:
        template = prompts.load(agent, prompt_id)
        rendered = template.render(payload)
        key = fixture_key(prompt_id, template.version, payload, tier.value)
        from app.llm.config import MODEL_NAMES

        model_name = MODEL_NAMES[tier]

        t0 = time.monotonic()
        fixture_hit = False
        repaired = False
        truncated = False
        compacted = False
        error: str | None = None
        prompt_tokens = 0
        completion_tokens = 0
        data: T | None = None

        try:
            if self.mode == "replay":
                record = self._fixtures.load(agent, key)
                if record is None:
                    raise FixtureMissing(
                        f"no fixture for {agent}/{key} "
                        f"(prompt_id={prompt_id} v{template.version} tier={tier.value})"
                    )
                fixture_hit = True
                data = output_schema.model_validate(record["response"])
                prompt_tokens = record["prompt_tokens"]
                completion_tokens = record["completion_tokens"]
            else:
                # EC-A-06: cap the outbound prompt regardless of provider limits.
                rendered, truncated = truncate_to_token_cap(rendered, MAX_INPUT_TOKENS)

                data, result, repaired, compacted, served_tier = await self._complete_live(
                    tier, rendered, output_schema, max_output_tokens, agent, prompt_id
                )
                tier = served_tier
                model_name = MODEL_NAMES[served_tier]
                prompt_tokens = result.prompt_tokens
                completion_tokens = result.completion_tokens

                if self.mode == "record":
                    self._fixtures.save(
                        agent,
                        key,
                        {
                            "response": data.model_dump(mode="json"),
                            "prompt_tokens": prompt_tokens,
                            "completion_tokens": completion_tokens,
                            "model": model_name,
                        },
                    )

            assert data is not None
            return LLMResult(
                data=data,
                model=model_name,
                tier=tier,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency_ms=int((time.monotonic() - t0) * 1000),
                cost=0.0 if fixture_hit else estimate_cost(tier, prompt_tokens, completion_tokens),
                fixture_hit=fixture_hit,
                repaired=repaired,
                truncated=truncated,
                compacted=compacted,
            )
        except Exception as e:
            error = str(e)
            raise
        finally:
            if self._log_call is not None:
                try:
                    await self._log_call(
                        trip_id=trip_id,
                        agent=agent,
                        prompt_id=prompt_id,
                        prompt_version=template.version,
                        tier=tier,
                        model=model_name,
                        prompt_tokens=prompt_tokens or None,
                        completion_tokens=completion_tokens or None,
                        latency_ms=int((time.monotonic() - t0) * 1000),
                        cost=(0.0 if fixture_hit else estimate_cost(tier, prompt_tokens, completion_tokens))
                        if prompt_tokens or completion_tokens
                        else None,
                        fixture_hit=fixture_hit,
                        error=error,
                    )
                except Exception:
                    # A telemetry write must never replace the in-flight
                    # LLM error (the engine dispatches on its exact type).
                    logger.exception("llm call logging failed (call outcome unaffected)")


_default_gateway: LLMGateway | None = None


def _default_adapter_factories(settings: Any) -> dict[ModelTier, Callable[[], Adapter]]:
    """Live adapters per tier. Claude (default) serves every logical tier; the
    original Groq/OpenAI/Gemini wiring stays available behind LLM_PROVIDER=groq."""
    from app.llm.adapters.anthropic_adapter import AnthropicAdapter
    from app.llm.adapters.gemini_adapter import GeminiAdapter
    from app.llm.adapters.groq_adapter import GroqAdapter
    from app.llm.adapters.openai_adapter import OpenAIAdapter

    if settings.LLM_PROVIDER == "anthropic":

        def anthropic_factory() -> Adapter:
            return AnthropicAdapter(settings.ANTHROPIC_API_KEY, effort=settings.CLAUDE_EFFORT)

        return dict.fromkeys(ModelTier, anthropic_factory)

    def groq_factory() -> Adapter:
        if not settings.GROQ_API_KEY:
            raise RuntimeError("GROQ_API_KEY is not set")
        return GroqAdapter(settings.GROQ_API_KEY)

    def openai_factory() -> Adapter:
        if not settings.OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY is not set")
        return OpenAIAdapter(settings.OPENAI_API_KEY)

    def gemini_factory() -> Adapter:
        if not settings.GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY is not set")
        return GeminiAdapter(settings.GEMINI_API_KEY)

    return {
        ModelTier.GROQ_70B: groq_factory,
        ModelTier.GROQ_8B: groq_factory,
        ModelTier.OPENAI_MINI: openai_factory,
        ModelTier.GEMINI_FLASH: gemini_factory,
    }


def _build_default_gateway() -> LLMGateway:
    from app.db.session import async_session_maker
    from app.llm.config import LIMITS, PROVIDER_OF, configure_provider
    from app.llm.counter_store import PostgresCounterStore
    from app.llm.logging import log_call
    from app.settings import settings

    configure_provider(settings.LLM_PROVIDER, settings.CLAUDE_MODEL)
    counter_store = PostgresCounterStore(async_session_maker)
    budgeters = {
        tier: TokenBudgeter(PROVIDER_OF[tier], LIMITS[tier], counter_store) for tier in ModelTier
    }
    adapter_factories = _default_adapter_factories(settings)

    # Only offer the Groq->Gemini fallback when a key is actually configured;
    # otherwise a Groq BudgetExhausted must keep its designed meaning (the
    # engine pauses the trip until the daily reset, EC-F-15).
    fallback_tiers: dict[ModelTier, ModelTier] = {}
    if settings.LLM_PROVIDER == "groq" and settings.GEMINI_API_KEY:
        fallback_tiers = {
            ModelTier.GROQ_70B: ModelTier.GEMINI_FLASH,
            ModelTier.GROQ_8B: ModelTier.GEMINI_FLASH,
        }

    async def _log(**kwargs: object) -> None:
        await log_call(async_session_maker, **kwargs)  # type: ignore[arg-type]

    backend_dir = Path(__file__).resolve().parent.parent.parent
    return LLMGateway(
        mode=settings.LLM_MODE,
        adapter_factories=adapter_factories,
        budgeters=budgeters,
        fixture_store=FixtureStore(backend_dir / settings.LLM_FIXTURES_DIR),
        log_call=_log,
        fallback_tiers=fallback_tiers,
    )


def get_default_gateway() -> LLMGateway:
    global _default_gateway
    if _default_gateway is None:
        _default_gateway = _build_default_gateway()
    return _default_gateway


def reset_default_gateway() -> None:
    """Test hook: force the next call() to rebuild the gateway from current settings."""
    global _default_gateway
    _default_gateway = None


async def call(
    *,
    agent: str,
    prompt_id: str,
    payload: dict,
    output_schema: type[T],
    tier: ModelTier,
    max_output_tokens: int,
    trip_id: str | None = None,
) -> LLMResult[T]:
    return await get_default_gateway().call(
        agent=agent,
        prompt_id=prompt_id,
        payload=payload,
        output_schema=output_schema,
        tier=tier,
        max_output_tokens=max_output_tokens,
        trip_id=trip_id,
    )

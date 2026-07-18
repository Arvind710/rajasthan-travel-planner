import json
import logging
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.llm import prompts
from app.llm.adapters.base import Adapter, AdapterResult
from app.llm.budgeter import TokenBudgeter
from app.llm.config import MAX_INPUT_TOKENS, estimate_cost
from app.llm.fixtures import FixtureStore, fixture_key
from app.llm.tokens import estimate_tokens, truncate_to_token_cap
from app.llm.types import (
    FixtureMissing,
    LLMLengthError,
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
    ) -> None:
        self.mode = mode
        self._adapter_factories = adapter_factories
        self._adapters: dict[ModelTier, Adapter] = {}
        self._budgeters = budgeters
        self._fixtures = fixture_store
        self._log_call = log_call

    def _get_adapter(self, tier: ModelTier) -> Adapter:
        if tier not in self._adapters:
            self._adapters[tier] = self._adapter_factories[tier]()
        return self._adapters[tier]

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

                budgeter = self._budgeters[tier]
                estimated = estimate_tokens(rendered) + max_output_tokens
                await budgeter.acquire(estimated)

                adapter = self._get_adapter(tier)
                data, result, repaired, compacted = await _complete_with_compaction(
                    adapter, rendered, output_schema, model_name, max_output_tokens,
                    acquire=budgeter.acquire,
                )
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


def _build_default_gateway() -> LLMGateway:
    from app.db.session import async_session_maker
    from app.llm.adapters.groq_adapter import GroqAdapter
    from app.llm.adapters.openai_adapter import OpenAIAdapter
    from app.llm.config import LIMITS, PROVIDER_OF
    from app.llm.counter_store import PostgresCounterStore
    from app.llm.logging import log_call
    from app.settings import settings

    counter_store = PostgresCounterStore(async_session_maker)
    budgeters = {
        tier: TokenBudgeter(PROVIDER_OF[tier], LIMITS[tier], counter_store) for tier in ModelTier
    }

    def groq_factory() -> Adapter:
        if not settings.GROQ_API_KEY:
            raise RuntimeError("GROQ_API_KEY is not set")
        return GroqAdapter(settings.GROQ_API_KEY)

    def openai_factory() -> Adapter:
        if not settings.OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY is not set")
        return OpenAIAdapter(settings.OPENAI_API_KEY)

    adapter_factories: dict[ModelTier, Callable[[], Adapter]] = {
        ModelTier.GROQ_70B: groq_factory,
        ModelTier.GROQ_8B: groq_factory,
        ModelTier.OPENAI_MINI: openai_factory,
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

from collections.abc import Callable

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import LLMCall
from app.llm.types import ModelTier


async def log_call(
    session_factory: Callable[[], AsyncSession],
    *,
    trip_id: str | None,
    agent: str,
    prompt_id: str,
    prompt_version: int,
    tier: ModelTier,
    model: str,
    prompt_tokens: int | None,
    completion_tokens: int | None,
    latency_ms: int,
    cost: float | None,
    fixture_hit: bool,
    error: str | None,
) -> None:
    async with session_factory() as session:
        session.add(
            LLMCall(
                trip_id=trip_id,
                agent_name=agent,
                prompt_id=prompt_id,
                prompt_version=prompt_version,
                tier=tier.value,
                model=model,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency_ms=latency_ms,
                cost=cost,
                fixture_hit=fixture_hit,
                error=error,
            )
        )
        await session.commit()

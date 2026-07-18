from collections.abc import Callable
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import LLMBudgetCounter


class CounterStore(Protocol):
    async def get(self, provider: str, day: str) -> tuple[int, int]:
        """Returns (requests_used, tokens_used) for the given provider/day."""
        ...

    async def increment(self, provider: str, day: str, requests: int, tokens: int) -> None: ...


class InMemoryCounterStore:
    """Process-local store. Does NOT survive a restart -- for quick/offline tests only."""

    def __init__(self) -> None:
        self._data: dict[tuple[str, str], tuple[int, int]] = {}

    async def get(self, provider: str, day: str) -> tuple[int, int]:
        return self._data.get((provider, day), (0, 0))

    async def increment(self, provider: str, day: str, requests: int, tokens: int) -> None:
        req, tok = self._data.get((provider, day), (0, 0))
        self._data[(provider, day)] = (req + requests, tok + tokens)


class PostgresCounterStore:
    """Persists daily counters in `llm_budget_counters` so they survive process restarts."""

    def __init__(self, session_factory: Callable[[], AsyncSession]) -> None:
        self._session_factory = session_factory

    async def get(self, provider: str, day: str) -> tuple[int, int]:
        async with self._session_factory() as session:
            row = await session.get(LLMBudgetCounter, (provider, day))
            if row is None:
                return (0, 0)
            return (row.requests_used, row.tokens_used)

    async def increment(self, provider: str, day: str, requests: int, tokens: int) -> None:
        # Atomic upsert: the previous SELECT-then-UPDATE read-modify-write
        # lost updates under concurrent processes/workers (the in-process
        # budgeter lock only serializes one process), letting the daily cap
        # be overrun.
        async with self._session_factory() as session:
            stmt = pg_insert(LLMBudgetCounter).values(
                provider=provider, date=day, requests_used=requests, tokens_used=tokens
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=[LLMBudgetCounter.provider, LLMBudgetCounter.date],
                set_={
                    "requests_used": LLMBudgetCounter.requests_used + requests,
                    "tokens_used": LLMBudgetCounter.tokens_used + tokens,
                },
            )
            await session.execute(stmt)
            await session.commit()

    async def _select_all(self) -> list[LLMBudgetCounter]:
        async with self._session_factory() as session:
            result = await session.execute(select(LLMBudgetCounter))
            return list(result.scalars())

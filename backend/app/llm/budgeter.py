import asyncio
from collections import deque

from app.llm.clock import Clock, RealClock
from app.llm.config import ProviderLimits
from app.llm.counter_store import CounterStore
from app.llm.types import BudgetExhausted


class TokenBudgeter:
    """Per-provider async token-bucket rate limiter.

    `acquire(estimated_tokens)` blocks (sleeps on the injected clock) until the
    RPM/TPM sliding window has room, then records the call. Daily RPD/TPD caps are
    persisted via `CounterStore` so they survive a process restart; exceeding a
    daily cap raises `BudgetExhausted` immediately instead of blocking.
    """

    def __init__(
        self,
        provider: str,
        limits: ProviderLimits,
        counter_store: CounterStore,
        clock: Clock | None = None,
    ) -> None:
        self.provider = provider
        self.limits = limits
        self._store = counter_store
        self.clock = clock or RealClock()
        self._events: deque[tuple[float, int]] = deque()
        self._lock = asyncio.Lock()

    def _prune(self, now: float) -> None:
        window_start = now - 60.0
        while self._events and self._events[0][0] < window_start:
            self._events.popleft()

    async def acquire(self, estimated_tokens: int) -> None:
        async with self._lock:
            today = self.clock.today()
            daily_requests, daily_tokens = await self._store.get(self.provider, today)
            if daily_requests + 1 > self.limits.rpd or daily_tokens + estimated_tokens > self.limits.tpd:
                raise BudgetExhausted(
                    f"{self.provider} daily budget exhausted: "
                    f"requests {daily_requests}/{self.limits.rpd}, tokens {daily_tokens}/{self.limits.tpd}",
                    reset_at=self.clock.next_reset_at(),
                )

            while True:
                now = self.clock.now()
                self._prune(now)
                req_count = len(self._events)
                tok_sum = sum(t for _, t in self._events)
                if req_count + 1 <= self.limits.rpm and tok_sum + estimated_tokens <= self.limits.tpm:
                    break
                oldest_ts = self._events[0][0]
                wait = max((oldest_ts + 60.0) - now, 0.01)
                await self.clock.sleep(wait)

            self._events.append((self.clock.now(), estimated_tokens))
            await self._store.increment(self.provider, today, 1, estimated_tokens)

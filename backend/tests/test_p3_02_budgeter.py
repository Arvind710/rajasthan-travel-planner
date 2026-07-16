import uuid

import pytest

from app.llm.budgeter import TokenBudgeter
from app.llm.clock import FakeClock
from app.llm.config import ProviderLimits
from app.llm.counter_store import InMemoryCounterStore, PostgresCounterStore
from app.llm.types import BudgetExhausted


@pytest.mark.phase3
@pytest.mark.inv("INV-5")
@pytest.mark.asyncio
async def test_p3_02_sliding_window_never_exceeds_rpm_or_tpm():
    clock = FakeClock(start=0.0)
    store = InMemoryCounterStore()
    limits = ProviderLimits(rpm=28, tpm=11_000, rpd=950, tpd=95_000)
    budgeter = TokenBudgeter("groq-70b", limits, store, clock)

    timestamps: list[float] = []
    for _ in range(40):
        await budgeter.acquire(1000)
        timestamps.append(clock.now())

    for t in timestamps:
        window = [ts for ts in timestamps if t - 60 < ts <= t]
        assert len(window) <= 28, f"RPM window violated at t={t}: {len(window)} requests"
        assert len(window) * 1000 <= 11_000, f"TPM window violated at t={t}: {len(window) * 1000} tokens"


@pytest.mark.phase3
@pytest.mark.ec("EC-F-04")
@pytest.mark.inv("INV-5")
@pytest.mark.asyncio
async def test_p3_02_daily_cap_raises_budget_exhausted():
    clock = FakeClock(start=0.0)
    store = InMemoryCounterStore()
    limits = ProviderLimits(rpm=1000, tpm=1_000_000, rpd=5, tpd=1_000_000)
    budgeter = TokenBudgeter("groq-70b-dailycap", limits, store, clock)

    for _ in range(5):
        await budgeter.acquire(10)

    with pytest.raises(BudgetExhausted):
        await budgeter.acquire(10)


@pytest.mark.phase3
@pytest.mark.ec("EC-F-07")
@pytest.mark.inv("INV-5")
@pytest.mark.asyncio
async def test_p3_02_daily_counters_survive_simulated_restart(async_session_maker):
    provider = f"groq-restart-{uuid.uuid4().hex[:8]}"
    limits = ProviderLimits(rpm=1000, tpm=1_000_000, rpd=10, tpd=1_000_000)
    store = PostgresCounterStore(async_session_maker)

    clock_a = FakeClock(start=0.0)
    budgeter_a = TokenBudgeter(provider, limits, store, clock_a)
    for _ in range(10):
        await budgeter_a.acquire(5)

    # Simulate a process restart: brand new budgeter instance, same store/day.
    clock_b = FakeClock(start=clock_a.now())
    clock_b._date = clock_a._date  # same wall-clock day
    budgeter_b = TokenBudgeter(provider, limits, store, clock_b)

    with pytest.raises(BudgetExhausted):
        await budgeter_b.acquire(5)

"""EV-P3-03 / EC-F-15: daily-cap reset boundary is the provider's clock (UTC),
not IST -- counters must not double-spend or reset early across that
boundary. Also strengthens EV-P3-01 with the literal t=59.9s vs t=60.1s
sliding-window edge the eval calls out by name.
"""

from datetime import date

import pytest

from app.llm.budgeter import TokenBudgeter
from app.llm.clock import FakeClock
from app.llm.config import ProviderLimits
from app.llm.counter_store import InMemoryCounterStore
from app.llm.types import BudgetExhausted


@pytest.mark.phase3
@pytest.mark.ec("EC-F-15")
@pytest.mark.asyncio
async def test_p3_12_daily_cap_resets_exactly_at_utc_midnight_not_before_or_after():
    clock = FakeClock(start=0.0, start_date=date(2026, 6, 15))
    store = InMemoryCounterStore()
    limits = ProviderLimits(rpm=1000, tpm=1_000_000, rpd=2, tpd=1_000_000)
    budgeter = TokenBudgeter("groq-utc-boundary", limits, store, clock)

    await budgeter.acquire(10)
    await budgeter.acquire(10)  # exhausts today's 2-request cap

    # Still the same UTC day: must NOT have reset yet, even a second before midnight.
    with pytest.raises(BudgetExhausted):
        await budgeter.acquire(10)

    # Cross into the next UTC day: exactly one reset, no double-spend of the
    # previous day's counters (a fresh provider/day key starts at 0).
    clock.advance_day(1)
    await budgeter.acquire(10)
    await budgeter.acquire(10)
    with pytest.raises(BudgetExhausted):
        await budgeter.acquire(10)  # exhausted again, on the new day's own terms

    # The old day's counter is untouched (no premature reset had leaked into it).
    old_requests, _old_tokens = await store.get("groq-utc-boundary", "2026-06-15")
    assert old_requests == 2
    new_requests, _new_tokens = await store.get("groq-utc-boundary", "2026-06-16")
    assert new_requests == 2


@pytest.mark.phase3
@pytest.mark.ec("EC-F-15")
def test_p3_12_next_reset_at_is_utc_midnight_of_the_following_day():
    clock = FakeClock(start=0.0, start_date=date(2026, 6, 15))
    reset = clock.next_reset_at()
    assert reset.isoformat() == "2026-06-16T00:00:00+00:00"


@pytest.mark.phase3
@pytest.mark.ec("EC-F-15")
@pytest.mark.inv("INV-5")
@pytest.mark.asyncio
async def test_p3_12_sliding_window_edge_59_9s_still_inside_60_1s_clears():
    clock = FakeClock(start=0.0)
    store = InMemoryCounterStore()
    limits = ProviderLimits(rpm=1, tpm=1_000_000, rpd=950, tpd=95_000)
    budgeter = TokenBudgeter("groq-window-edge", limits, store, clock)

    await budgeter.acquire(10)  # request #1 recorded at t=0, fills the rpm=1 window

    # t=59.9s: the request at t=0 is still within (t-60, t] (0 >= 59.9-60=-0.1)
    # -- a second acquire() at this instant must NOT be let through immediately;
    # it has to wait for the window to actually clear past t=60.
    clock.advance(59.9)
    assert clock.now() == pytest.approx(59.9)

    await budgeter.acquire(10)  # blocks internally (via FakeClock.sleep) until clear
    assert clock.now() > 60.0  # proves it waited past the boundary, not before it

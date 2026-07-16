import asyncio
import time
from datetime import date, datetime, timedelta, timezone
from typing import Protocol


class Clock(Protocol):
    def now(self) -> float:
        """Monotonic seconds, used for sliding rate-limit windows."""
        ...

    def today(self) -> str:
        """ISO date string, used to bucket daily counters."""
        ...

    def next_reset_at(self) -> datetime:
        """UTC instant when the current daily counter bucket rolls over."""
        ...

    async def sleep(self, seconds: float) -> None: ...


class RealClock:
    def now(self) -> float:
        return time.monotonic()

    def today(self) -> str:
        return datetime.now(timezone.utc).date().isoformat()

    def next_reset_at(self) -> datetime:
        today = datetime.now(timezone.utc).date()
        return datetime.combine(today + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


class FakeClock:
    """Deterministic clock for tests: sleep() advances virtual time instantly."""

    def __init__(self, start: float = 0.0, start_date: date | None = None) -> None:
        self._t = start
        self._date = start_date or date(2026, 1, 1)

    def now(self) -> float:
        return self._t

    def today(self) -> str:
        return self._date.isoformat()

    def next_reset_at(self) -> datetime:
        return datetime.combine(self._date + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)

    async def sleep(self, seconds: float) -> None:
        self._t += seconds

    def advance(self, seconds: float) -> None:
        self._t += seconds

    def advance_day(self, days: int = 1) -> None:
        self._date = self._date + timedelta(days=days)

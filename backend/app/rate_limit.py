"""Phase 8 §4.5: rate limiting (slowapi/`limits`, in-memory storage --
single-process deployment; swap the storage backend for a real one before
running >1 worker process).

A single shared `Limiter` so every router can decorate its own routes
without re-instantiating one. `settings.RATE_LIMIT_ENABLED=False` (tests
that would otherwise be flaky under load, or a deliberate ops override)
disables enforcement globally without touching route code.
"""

from __future__ import annotations

import time

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.settings import settings

# `headers_enabled=True` is deliberately NOT set: slowapi's decorator-based
# `@limiter.limit(...)` tries to inject rate-limit headers directly onto the
# endpoint's return value when that flag is on, which crashes for any route
# returning a plain Pydantic model (as every route here does) rather than a
# raw `Response` -- a known decorator/`headers_enabled` incompatibility.
# `app/main.py`'s `RateLimitExceeded` handler computes `Retry-After` itself
# instead, via `compute_retry_after` below.
limiter = Limiter(key_func=get_remote_address, enabled=settings.RATE_LIMIT_ENABLED)


def compute_retry_after(request: object) -> int | None:
    """Computed by hand (see the `headers_enabled` note above) from the
    `(limit_item, args)` tuple slowapi stashes on `request.state` the
    instant a limit is evaluated -- works for both the passing and
    exceeded case, but callers only need it in the 429 handler."""
    view_rate_limit = getattr(getattr(request, "state", None), "view_rate_limit", None)
    if not view_rate_limit:
        return None
    limit_item, args = view_rate_limit
    try:
        window_stats = limiter.limiter.get_window_stats(limit_item, *args)
        return max(1, int(window_stats[0] - time.time()) + 1)
    except Exception:
        return None


def trip_id_key(request: object) -> str:
    """Per-trip (not per-IP) key for the `messages` endpoint -- a shared
    family planning session from one IP must not starve unrelated trips,
    and one trip shouldn't get more budget just because many IPs hit it."""
    path_params = getattr(request, "path_params", {})
    trip_id = path_params.get("trip_id")
    return trip_id or get_remote_address(request)  # type: ignore[arg-type]

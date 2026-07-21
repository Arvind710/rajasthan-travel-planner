"""Resilient Overpass access layer.

The public Overpass API is the historically-flaky part of this pipeline. Three
distinct failure modes, each needing its own fix:

* **Slot-limit 429s** -- every public instance runs ~2 concurrent slots per
  client IP and *tells you* when the next one frees up via `/api/status`.
  Firing without checking is what produces the 429 storms. We poll status and
  wait for a real slot first.
* **Heavy-query 504/timeouts** -- a wide multi-category query over a large bbox
  is expensive. When one times out we *subdivide* the bbox into quarters and
  fetch those instead; small tiles almost always complete.
* **Dead / overloaded mirrors** -- we rotate across several public endpoints so
  one bad instance just moves us to the next.

Nothing here fabricates data: it only governs *how* we reach Overpass. The
returned body is Overpass's own verbatim JSON.
"""
import asyncio
import json
import logging
import re

import httpx

logger = logging.getLogger(__name__)

# Public Overpass instances, tried in order. Each entry is the API base
# (…/api); `/interpreter` and `/status` hang off it.
OVERPASS_MIRRORS = [
    "https://overpass-api.de/api",
    "https://maps.mail.ru/osm/tools/overpass/api",
    "https://overpass.kumi.systems/api",
    # overpass.private.coffee was fully down (errors on /status and
    # /interpreter) during the KB build -- dropped so it doesn't waste a retry
    # cycle per tile. Re-add if it recovers.
]

# Per-attempt request timeout. Kept modest so a stuck mirror fails fast and we
# move on / subdivide rather than hanging the whole run.
REQUEST_TIMEOUT = 90.0
MAX_SLOT_WAIT = 12.0  # if a slot is further off than this, hop to the next
                      # (likely-freer) mirror instead of blocking on a busy one
MAX_SUBDIVISION_DEPTH = 2  # a quadrant can split into 4, and each of those into 4


_SLOTS_NOW_RE = re.compile(r"(\d+)\s+slots?\s+available\s+now", re.I)
_SLOT_AFTER_RE = re.compile(r"Slot available after:.*?in\s+(-?\d+)\s+seconds", re.I)


async def _slot_wait_seconds(client, base: str) -> float:
    """Consult a mirror's /api/status. Returns how long to wait before we have
    a slot (0.0 = a slot is free now). Best-effort: any parse/network failure
    returns 0.0 so we simply try the query."""
    try:
        resp = await client.get(f"{base}/status", check_robots=False, timeout=15.0)
        if resp.status_code != 200:
            return 0.0
        text = resp.text
        m = _SLOTS_NOW_RE.search(text)
        if m and int(m.group(1)) > 0:
            return 0.0
        waits = [int(s) for s in _SLOT_AFTER_RE.findall(text)]
        # Positive waits only; a negative "in -3 seconds" means already free.
        positive = [w for w in waits if w > 0]
        if not positive:
            return 0.0
        return float(min(positive))
    except Exception:
        return 0.0


async def _try_mirror(client, base: str, query: str) -> tuple[str, object]:
    """One slot-aware POST attempt against a single mirror. Returns:
      ("ok", Response)  -- got a 200
      ("busy", wait)    -- no free slot (or 429/503): `wait` is seconds until one
      ("timeout", None) -- request timed out / query too heavy -> subdivide
      ("error", None)   -- other transient network/5xx; just try the next mirror
    Distinguishing "busy" (wait & retry) from "timeout" (subdivide) is the key:
    subdividing a slot-contended query only multiplies the load."""
    wait = await _slot_wait_seconds(client, base)
    if wait > MAX_SLOT_WAIT:
        return ("busy", wait)
    if wait > 0:
        await asyncio.sleep(wait + 1.0)

    try:
        resp = await client.post(
            f"{base}/interpreter", data={"data": query}, check_robots=False, timeout=REQUEST_TIMEOUT
        )
    except httpx.TimeoutException:
        logger.warning("overpass %s: timeout", base)
        return ("timeout", None)
    except Exception as exc:  # network error
        logger.warning("overpass %s: %s", base, exc)
        return ("error", None)

    if resp.status_code == 200:
        return ("ok", resp)
    if resp.status_code in (429, 503):
        return ("busy", 30.0)
    if resp.status_code in (500, 502, 504):
        # gateway timeout -> the query was too heavy for this mirror
        return ("timeout", None)
    resp.raise_for_status()  # hard 4xx (bad query) -- surface it
    return ("error", None)


def _bbox_query(bbox: str, body_template: str) -> str:
    """`body_template` contains the statement block; `{bbox}` is substituted."""
    return body_template.format(bbox=bbox)


def _split_bbox(bbox: str) -> list[str]:
    min_lat, min_lon, max_lat, max_lon = map(float, bbox.split(","))
    mid_lat = (min_lat + max_lat) / 2.0
    mid_lon = (min_lon + max_lon) / 2.0
    return [
        f"{min_lat},{min_lon},{mid_lat},{mid_lon}",
        f"{min_lat},{mid_lon},{mid_lat},{max_lon}",
        f"{mid_lat},{min_lon},{max_lat},{mid_lon}",
        f"{mid_lat},{mid_lon},{max_lat},{max_lon}",
    ]


MAX_ROUNDS = 4  # how many times to sweep all mirrors when they're only busy


async def fetch_bbox(client, bbox: str, body_template: str, depth: int = 0) -> list[dict]:
    """Fetch all Overpass elements in `bbox`, resilient across mirrors. Waits &
    retries when mirrors are merely slot-busy; subdivides only when a query
    actually times out. Returns the merged `elements` list (verbatim from
    Overpass). Raises only if every strategy is exhausted at the top level."""
    query = _bbox_query(bbox, body_template)

    saw_timeout = False
    for _round in range(MAX_ROUNDS):
        soonest_slot: float | None = None
        for base in OVERPASS_MIRRORS:
            status, val = await _try_mirror(client, base, query)
            if status == "ok":
                try:
                    return json.loads(val.text).get("elements", [])  # type: ignore[union-attr]
                except json.JSONDecodeError:
                    logger.warning("overpass %s: non-JSON body", base)
                    continue
            if status == "timeout":
                saw_timeout = True
            elif status == "busy" and isinstance(val, (int, float)):
                soonest_slot = val if soonest_slot is None else min(soonest_slot, val)

        # A heavy query timed out somewhere -> subdivide (smaller tiles finish).
        if saw_timeout and depth < MAX_SUBDIVISION_DEPTH:
            logger.info("overpass: bbox %s timed out, subdividing (depth %d)", bbox, depth + 1)
            merged: list[dict] = []
            seen: set[tuple] = set()
            for sub in _split_bbox(bbox):
                try:
                    for el in await fetch_bbox(client, sub, body_template, depth + 1):
                        key = (el.get("type"), el.get("id"))
                        if key not in seen:
                            seen.add(key)
                            merged.append(el)
                except Exception as exc:
                    logger.warning("overpass: sub-tile %s failed: %s", sub, exc)
            return merged

        # Only slot contention -> wait for the soonest slot and sweep again.
        if soonest_slot is not None:
            nap = min(soonest_slot, 30.0) + 1.0
            logger.info("overpass: all mirrors busy for %s, waiting %.0fs", bbox, nap)
            await asyncio.sleep(nap)

    raise RuntimeError(f"Overpass bbox {bbox}: mirrors exhausted after {MAX_ROUNDS} rounds")

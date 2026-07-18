"""Verification Agent (Phase 5 §4.8, architecture.md §4.3) -- pure code, no
LLM step. Async pool (10 concurrent, 8s per-request timeout, 1 retry)
HEAD->GET's every outgoing link surfaced by SECTION_BUILD's candidates,
classifies each `verified|redirected|unknown|dead`, and applies the EC-G
rules: a soft-404 (redirect to a materially different/shorter path or a
different domain) is `redirected`, never `verified`; 403/429 is `unknown`
(rate-limited/bot-blocked, not confirmed dead); a domain that fails N times
in a row trips a circuit breaker (its remaining links go `unknown` in one
decision, other domains proceed unaffected); the whole pass has a 15s
wall-clock budget -- whatever hasn't finished ships `unverified` and never
blocks the plan.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

WALL_CLOCK_BUDGET_S = 15.0
CONCURRENCY = 10
PER_REQUEST_TIMEOUT_S = 8.0
MAX_RETRIES = 1
DOMAIN_FAILURE_CIRCUIT_BREAKER = 3


@dataclass(frozen=True)
class VerifyConfig:
    """§4.8's real production numbers are the defaults; tests inject a
    faster config (e.g. a 0.3s per-request timeout against a local
    `mock_http` server) so a timeout/wall-clock-budget scenario doesn't cost
    the real 8s/15s in the suite."""

    wall_clock_budget_s: float = WALL_CLOCK_BUDGET_S
    concurrency: int = CONCURRENCY
    per_request_timeout_s: float = PER_REQUEST_TIMEOUT_S
    max_retries: int = MAX_RETRIES
    domain_failure_circuit_breaker: int = DOMAIN_FAILURE_CIRCUIT_BREAKER


DEFAULT_CONFIG = VerifyConfig()

VERIFIED = "verified"
REDIRECTED = "redirected"
UNKNOWN = "unknown"
DEAD = "dead"
UNVERIFIED = "unverified"


@dataclass
class LinkCheckResult:
    url: str
    status: str
    checked_at: datetime | None = None
    final_url: str | None = None
    note: str | None = None


def _domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower()
    except ValueError:
        return url


def _is_soft_404(original: str, final: str) -> bool:
    """EC-G-01: a redirect to a different domain, or to root/a materially
    shorter path (the classic "listing vanished, bounced to the homepage"
    pattern) is a soft-404 -- never `verified`."""
    o, f = urlparse(original), urlparse(final)
    if o.netloc.lower() != f.netloc.lower():
        return True
    o_path = o.path.rstrip("/")
    f_path = f.path.rstrip("/")
    if o_path == f_path:
        return False
    return f_path in ("", "/") or len(f_path) < len(o_path) * 0.5


def _classify(url: str, resp: httpx.Response) -> LinkCheckResult:
    now = datetime.now(timezone.utc)
    final_url = str(resp.url)
    if resp.status_code in (403, 429):
        return LinkCheckResult(url=url, status=UNKNOWN, checked_at=now, final_url=final_url, note=f"HTTP {resp.status_code}")
    if resp.status_code >= 400:
        return LinkCheckResult(url=url, status=DEAD, checked_at=now, final_url=final_url, note=f"HTTP {resp.status_code}")
    if _is_soft_404(url, final_url):
        return LinkCheckResult(url=url, status=REDIRECTED, checked_at=now, final_url=final_url)
    return LinkCheckResult(url=url, status=VERIFIED, checked_at=now, final_url=final_url)


async def _check_one(client: httpx.AsyncClient, url: str, config: VerifyConfig) -> LinkCheckResult:
    last_note = "request failed"
    for _attempt in range(config.max_retries + 1):
        try:
            resp = await client.head(url, timeout=config.per_request_timeout_s, follow_redirects=True)
            if resp.status_code in (405, 501):  # some servers reject HEAD outright
                resp = await client.get(url, timeout=config.per_request_timeout_s, follow_redirects=True)
            return _classify(url, resp)
        except httpx.TimeoutException:
            last_note = "timed out"
        except httpx.HTTPError as e:
            last_note = str(e)
    return LinkCheckResult(url=url, status=UNKNOWN, checked_at=datetime.now(timezone.utc), note=last_note)


class _DomainBreaker:
    """EC-G-03: a domain that fails `config.domain_failure_circuit_breaker`
    times in a row trips -- its remaining links go `unknown` in one decision
    without further requests, other domains proceed unaffected."""

    def __init__(self, threshold: int) -> None:
        self._threshold = threshold
        self._failures: dict[str, int] = {}
        self._tripped: set[str] = set()
        self._lock = asyncio.Lock()

    async def is_tripped(self, domain: str) -> bool:
        async with self._lock:
            return domain in self._tripped

    async def record(self, domain: str, status: str) -> None:
        if status not in (DEAD, UNKNOWN):
            return
        async with self._lock:
            self._failures[domain] = self._failures.get(domain, 0) + 1
            if self._failures[domain] >= self._threshold:
                self._tripped.add(domain)
                logger.warning("verify_domain_circuit_breaker_tripped domain=%s", domain)


async def _verify_one(
    key: str, url: str, *, client: httpx.AsyncClient, sem: asyncio.Semaphore, breaker: _DomainBreaker, config: VerifyConfig
) -> tuple[str, LinkCheckResult]:
    domain = _domain(url)
    if await breaker.is_tripped(domain):
        return key, LinkCheckResult(url=url, status=UNKNOWN, checked_at=datetime.now(timezone.utc), note="domain circuit breaker tripped")
    async with sem:
        result = await _check_one(client, url, config)
    await breaker.record(domain, result.status)
    return key, result


async def verify_links(
    links: list[tuple[str, str]], *, client: httpx.AsyncClient | None = None, config: VerifyConfig = DEFAULT_CONFIG
) -> dict[str, LinkCheckResult]:
    """`links`: (key, url) pairs -- `key` lets callers map a result back to
    the exact plan node (e.g. "stays:stay-udaipur-splurge:0"). Never raises;
    whatever doesn't finish inside `config.wall_clock_budget_s` ships
    `unverified` rather than blocking the plan (EC-G-04)."""
    results: dict[str, LinkCheckResult] = {}
    if not links:
        return results

    own_client = client is None
    client = client or httpx.AsyncClient()
    sem = asyncio.Semaphore(config.concurrency)
    breaker = _DomainBreaker(config.domain_failure_circuit_breaker)

    async def _worker(key: str, url: str) -> None:
        result_key, result = await _verify_one(key, url, client=client, sem=sem, breaker=breaker, config=config)
        results[result_key] = result

    tasks = [asyncio.create_task(_worker(key, url)) for key, url in links]
    try:
        await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=config.wall_clock_budget_s)
    except TimeoutError:
        for t in tasks:
            if not t.done():
                t.cancel()
        # Let the cancellations actually land before (possibly) closing the
        # client below -- otherwise cancelled workers may still hold
        # connections during aclose(), and abandoned tasks warn at GC time.
        await asyncio.gather(*tasks, return_exceptions=True)
    finally:
        if own_client:
            await client.aclose()

    for key, url in links:
        if key not in results:
            results[key] = LinkCheckResult(url=url, status=UNVERIFIED, checked_at=None, note="verification wall-clock budget exceeded")
    return results


# --- price re-check (EC-G-05, ENABLE_OTA_SCRAPE-gated) -------------------------


@dataclass
class PriceConflict:
    kb_band_inr: float
    live_price_inr: float
    ratio: float
    note: str


def check_price_conflict(kb_band_inr: float, live_price_inr: float, checked_at: datetime) -> PriceConflict | None:
    """Pure comparison: a live re-fetched price >= 2x the KB band estimate is
    a conflict -- the live price wins display (with its timestamp), the
    discrepancy is logged, never silently averaged. The actual live fetch
    (Playwright, behind `settings.ENABLE_OTA_SCRAPE`, top stay picks only,
    <=10 pages per §4.8) is a documented, deliberately out-of-scope
    integration for this pass -- see PROGRESS.md; this is the tested,
    real decision function it will call once wired to a live scraper."""
    if kb_band_inr <= 0:
        return None
    ratio = live_price_inr / kb_band_inr
    if ratio < 2.0:
        return None
    return PriceConflict(
        kb_band_inr=kb_band_inr,
        live_price_inr=live_price_inr,
        ratio=round(ratio, 2),
        note=f"Live price (₹{live_price_inr:,.0f}, as of {checked_at.strftime('%d %b')}) is {ratio:.1f}x the KB band estimate -- showing the live figure.",
    )


# --- applying results back onto plan candidates ---------------------------------


def collect_links_from_candidates(
    stays: list[dict], transport_legs: list[dict], experiences_notes: list[dict] | None = None
) -> list[tuple[str, str]]:
    """Every outgoing link SECTION_BUILD produced so far, keyed so results
    can be written back to the exact node. `experiences_notes` is accepted
    for forward-compatibility but currently unused -- the Experiences Agent
    has no dedicated LLM/link step yet (§4.4)."""
    out: list[tuple[str, str]] = []
    for i, s in enumerate(stays):
        for j, link in enumerate(s.get("links") or []):
            out.append((f"stays:{i}:{j}", link["url"]))
    for i, leg in enumerate(transport_legs):
        for j, link in enumerate(leg.get("links") or []):
            out.append((f"transport:{i}:{j}", link["url"]))
    return out


def apply_verification(
    stays: list[dict], transport_legs: list[dict], results: dict[str, LinkCheckResult]
) -> tuple[list[dict], list[dict], dict[str, dict]]:
    """EC-G-06: a dead link with a live alternate is promoted (dead dropped,
    alive moved to the front) -- the property/leg itself is always retained,
    never discarded over one dead URL. A link that's the ONLY one and it's
    dead is stripped + the node flagged, never silently left dangling.
    Returns (stays, transport_legs, node_verification) where
    `node_verification` maps "stays:<i>"/"transport:<i>" -> the worst status
    seen among that node's remaining+dropped links, for Composer to stamp
    onto `NodeMeta.verification`."""
    node_status: dict[str, dict] = {}
    _apply_to_section(stays, "stays", results, node_status)
    _apply_to_section(transport_legs, "transport", results, node_status)
    return stays, transport_legs, node_status


_STATUS_SEVERITY = {VERIFIED: 0, REDIRECTED: 1, UNKNOWN: 2, UNVERIFIED: 2, DEAD: 3}


def _apply_to_section(items: list[dict], prefix: str, results: dict[str, LinkCheckResult], node_status: dict[str, dict]) -> None:
    for i, item in enumerate(items):
        links = item.get("links") or []
        if not links:
            continue
        checked = []
        worst_status = VERIFIED
        latest_checked_at: datetime | None = None
        for j, link in enumerate(links):
            key = f"{prefix}:{i}:{j}"
            result = results.get(key)
            if result is None:
                continue
            checked.append((link, result))
            if _STATUS_SEVERITY[result.status] > _STATUS_SEVERITY[worst_status]:
                worst_status = result.status
            if result.checked_at and (latest_checked_at is None or result.checked_at > latest_checked_at):
                latest_checked_at = result.checked_at

        alive = [(link, r) for link, r in checked if r.status in (VERIFIED, REDIRECTED)]
        dead = [link for link, r in checked if r.status == DEAD]
        if dead and alive:
            # EC-G-06: promote a live alternate to the front, drop the dead one(s).
            alive_links = [link for link, _r in alive]
            item["links"] = alive_links + [link for link in links if link not in alive_links and link not in dead]
            # Worst status over every link still ON the node -- including
            # kept unknown/unverified ones, not just the alive set.
            kept_statuses = [r.status for link, r in checked if link not in dead]
            worst_status = max(kept_statuses, key=lambda s: _STATUS_SEVERITY[s], default=VERIFIED)
        elif dead and not alive:
            # Only link(s) were dead: strip, keep the entity, flag it. Folded
            # straight into `rationale` (not a bare extra dict key) so it
            # survives the NodeMeta.model_validate() round-trip in
            # app/agents/composer.py, which silently drops unknown keys.
            item["links"] = []
            flag = "Primary link unavailable -- verify directly before booking."
            item["rationale"] = f"{item['rationale']} {flag}" if item.get("rationale") else flag

        node_status[f"{prefix}:{i}"] = {
            "status": worst_status,
            "checked_at": latest_checked_at.isoformat() if latest_checked_at else None,
        }

"""Phase 9 §4.5/§6, EV-P9-06: scripted post-deploy production smoke test.

Exercises the REAL deployed API end-to-end with a real (small) live LLM
spend: healthz, create a trip, stream SSE to completion, render the PDF,
create + resolve a share link. Prints timings for each step. This is the
"real end-to-end plan generated in prod" the phase's acceptance criteria
asks for -- run it once right after every deploy, and paste its output
(with the trip id) into PROGRESS.md.

Usage:
    python3 scripts/prod_smoke.py https://api.yourdomain.com

Exits non-zero on the first failed step (never leaves an operator
guessing which one broke).
"""

from __future__ import annotations

import sys
import time

import httpx

CLARIFY_MAX_ROUNDS = 6
# A healthy full live run is minutes, not seconds: SECTION_BUILD's six
# domains each make a real Groq call, then BUDGET_RECONCILE + up to two
# CRITIC_LOOP rounds (OpenAI) + VERIFY's link checks + COMPOSE's polish,
# every call subject to free-tier latency/TPM pacing and the Groq->Gemini
# fallback tier. Measured ~6 min end-to-end (2026-07-21), so the old 120s
# ceiling failed on perfectly healthy trips. 7 min leaves headroom without
# hanging an operator forever on a genuinely stuck run.
SSE_TIMEOUT_S = 420
POLL_INTERVAL_S = 2


def _step(name: str):
    print(f"\n--- {name} ---")
    return time.monotonic()


def _done(t0: float) -> None:
    print(f"    ok ({time.monotonic() - t0:.1f}s)")


def main() -> None:
    if len(sys.argv) != 2:
        print("usage: python3 scripts/prod_smoke.py https://api.yourdomain.com")
        sys.exit(1)
    base_url = sys.argv[1].rstrip("/")

    client = httpx.Client(base_url=base_url, timeout=30.0, follow_redirects=True)

    t0 = _step("healthz")
    r = client.get("/healthz")
    assert r.status_code == 200, f"healthz returned {r.status_code}: {r.text}"
    _done(t0)

    t0 = _step("create trip (real live LLM call)")
    r = client.post(
        "/api/v1/trips",
        json={"message": "3 days in Jaipur, mid-range budget, we love forts and good food, a couple in December."},
    )
    assert r.status_code == 200, f"create trip failed {r.status_code}: {r.text}"
    trip_id = r.json()["trip_id"]
    print(f"    trip_id={trip_id}")
    _done(t0)

    t0 = _step("stream to DONE (auto-answering CLARIFY with 'You decide')")
    deadline = time.monotonic() + SSE_TIMEOUT_S
    state = None
    rounds = 0
    while time.monotonic() < deadline:
        # A real client always has the SSE stream open while it waits, which
        # is what triggers a paused trip's resume (GET /stream fires it --
        # see app/api/trips.py). Pure REST polling here would silently miss
        # that and hang forever on any INTAKE/provider timeout pause.
        try:
            with client.stream("GET", f"/api/v1/trips/{trip_id}/stream", timeout=2.0) as sr:
                next(sr.iter_lines(), None)
        except httpx.HTTPError:
            pass
        r = client.get(f"/api/v1/trips/{trip_id}/plan")
        body = r.json()
        state = body.get("state")
        if state == "DONE":
            break
        if state == "CLARIFY" and rounds < CLARIFY_MAX_ROUNDS:
            client.post(f"/api/v1/trips/{trip_id}/messages", json={"message": "You decide"})
            rounds += 1
        time.sleep(POLL_INTERVAL_S)
    assert state == "DONE", f"trip never reached DONE within {SSE_TIMEOUT_S}s (last state={state})"
    # DONE alone is not success: a state that times out and degrades to
    # COMPOSE still reaches DONE with a 0-day plan (seen live 2026-07-21,
    # when ROUTE_SEARCH's per-city KB counts blew its wall-clock budget
    # cross-region and every plan came out empty behind green checks).
    days = (body.get("plan") or {}).get("days") or []
    assert len(days) > 0, "trip reached DONE but the plan has 0 days (a state degraded mid-pipeline)"
    print(f"    plan has {len(days)} day(s)")
    _done(t0)

    t0 = _step("PDF export")
    r = client.get(f"/api/v1/trips/{trip_id}/plan.pdf")
    assert r.status_code == 200, f"PDF export failed {r.status_code}"
    assert r.headers.get("content-type", "").startswith("application/pdf")
    assert len(r.content) > 1000, "PDF suspiciously small"
    _done(t0)

    t0 = _step("ICS export")
    r = client.get(f"/api/v1/trips/{trip_id}/plan.ics")
    assert r.status_code == 200, f"ICS export failed {r.status_code}"
    _done(t0)

    t0 = _step("share link create + resolve")
    r = client.post(f"/api/v1/trips/{trip_id}/share", json={})
    assert r.status_code == 200, f"share create failed {r.status_code}: {r.text}"
    token = r.json()["token"]
    r = client.get(f"/api/v1/shared/{token}")
    assert r.status_code == 200, f"share resolve failed {r.status_code}: {r.text}"
    _done(t0)

    print(f"\nAll smoke checks passed against {base_url}. trip_id={trip_id}")


if __name__ == "__main__":
    main()

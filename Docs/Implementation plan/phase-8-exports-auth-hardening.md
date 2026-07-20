# Phase 8 — Exports, Sharing, Auth, Observability & Hardening

> You are Gemini 3.1 Pro (high) in Antigravity, implementing Phase 8 of 9. Read this file, then `PROGRESS.md`, then `Docs/architecture.md` §4.5, §6 and problem-statement §8.9, §11. Definition of done = every box in §6.

## 1 · Context capsule

The product works end-to-end (Phases 0–7). This phase makes it shippable: the §8.9 export/share surface, guest-first auth, the observability the architecture promised (`agent_traces`/`llm_calls` are already populated — now surface them), and production hardening (rate limits, PII encryption, data deletion, nightly re-verification). Guest mode is sacred: planning never requires an account; auth exists to *save*.

## 2 · Starting state

Full planning pipeline + full frontend; `plans`, `llm_calls`, `agent_traces`, `verification_results`, `ingestion_logs` tables populated; share page route exists unwired; APScheduler registry exists with manual triggers.

## 3 · Objective & scope

**In:** PDF + .ics exports, share tokens + read-only page, Google-Maps-list link export, guest→account auth (Supabase), admin observability page, rate limiting, PII column encryption, delete-my-data, nightly jobs (link re-check for saved plans, event/advisory refresh), error tracking, security pass.
**Out:** deployment + evals (Phase 9), price-watch/reminders (product Phase 2 — not ours).

## 4 · Tasks

### 4.1 Exports
- **PDF** (`GET /trips/{id}/plan.pdf`): WeasyPrint template rendering the PlanDocument tree — print-designed (cover with trip theme + route, day pages, stays, checklist, budget, practical appendix; page numbers; links as printed URLs + QR for the share link). Same tree as the web — no separate content path. Generated async; cached per plan_version.
- **Calendar** (`plan.ics`): one VEVENT per activity/meal/transport leg with local times (Asia/Kolkata), location coords, booking link in description; VALARM on checklist deadlines.
- **Map export:** "Open in Google Maps" — generated link(s) with all day pins (respect URL waypoint limits: chunk per day).

### 4.2 Sharing
`POST /trips/{id}/share` → unguessable token (32-byte urlsafe), optional expiry; `GET /shared/{token}` (backend) + `/s/[token]` (frontend read-only page: plan document minus revision chat/panel, "Plan your own" CTA). Revocation endpoint. Shared view never exposes PII beyond the plan content itself; owner name omitted.

### 4.3 Auth (Supabase Auth)
Guest trips: anonymous UUID in a signed httpOnly cookie (already implicit — formalize). "Save this plan" → Supabase social login (Google) + email magic link; on first login, adopt the guest cookie's trips (ownership transfer). Route protection: `/trips` list page (My Trips) for logged-in users. Backend verifies Supabase JWTs via middleware; trips carry `owner_id nullable` (null = guest). No password auth. Frontend: minimal, on-brand auth sheet — not a separate page.

### 4.4 Admin observability (`/admin`, backend-served or gated frontend route, HTTP basic auth via env)
Panels (server-rendered tables/simple charts are fine — this is internal): per-plan cost & token breakdown by agent (from `llm_calls`), per-agent latency p50/p95 (from `agent_traces`), plans/day + completion vs FAILED rate, verification failure rate by domain, KB freshness (per-source last successful run + row deltas from `ingestion_logs`), Groq/OpenAI daily budget consumption vs caps, plan-quality telemetry hooks (thumbs per section — add the frontend affordance + `POST /feedback`).

### 4.5 Hardening
- **Rate limiting** (slowapi/starlette middleware): `POST /trips` 5/hour/IP (burst 2), messages 30/hour/trip; 429 with friendly frontend handling.
- **PII encryption:** application-layer encryption (Fernet, key from env) for `traveller_profiles` sensitive JSONB (nationality/passport-adjacent, party composition, dates configurable via a documented field list); decrypt only in profile agent context.
- **Delete-my-data:** authenticated `DELETE /me` (cascade trips/profiles/plans/traces) + guest equivalent via trip-scoped token; frontend entry point in footer; document retention policy in `Docs/privacy.md` (LLM provider flags: Groq/OpenAI no-training settings noted).
- **Nightly jobs** (activate the APScheduler registry): link re-verification for saved plans (dead → flag + email-less in-app notice on next open), event/advisory refresh, weekly stay price-band refresh, `llm_calls` daily-counter reset audit.
- **Error tracking:** Sentry (free tier) both apps, PII-scrubbed; structured JSON logging with trip_id correlation ids.
- **Security pass:** dependency audit (`pip-audit`, `pnpm audit`), CORS locked to the frontend origin, security headers (CSP, HSTS ready), SSE endpoints covered by rate limiter, secrets never logged (grep test on log output in tests).

## 5 · Deliverables
Exports, share flow, auth, admin page, hardening set, nightly jobs live, `Docs/privacy.md`, PROGRESS.md entry.

## 6 · Acceptance criteria
- [x] PDF for a golden trip: opens valid, every §8 section present, links resolve, second request served from cache (log proof); generation < 10 s. *(EV-P8-03, `tests/test_p8_hardening.py`; also verified at 200 activities/20 days <10s.)*
- [x] .ics imports cleanly into Google Calendar (validate with an ics linter in tests); events carry correct IST times + alarms on ≥1 deadline. *(EV-P8-04; `icalendar` round-trip parse doubles as the linter, UTC+0/UTC-5 client mapping asserted.)*
- [x] Share flow e2e: create token → incognito fetch renders read-only plan → revoke → 404/410; no PII in shared payload (assert fields). *(EV-P8-02.)*
- [x] Guest → login adoption test: plan as guest, log in, trip appears in My Trips with ownership transferred. *(EV-P8-01, incl. a real concurrent-adoption race.)*
- [x] `/admin` renders all listed panels from real local data; basic-auth gated; loads < 2 s. *(manual smoke + `test_ev_p8_admin_page_loads_under_2s`.)*
- [x] Rate-limit test: 6th trip creation in an hour → 429 + friendly UI message; SSE unaffected for existing trips. *(EV-P8-05 + `test_ev_p8_05_sse_stream_unaffected_by_trip_creation_rate_limit`.)*
- [x] Encryption test: DB dump of `traveller_profiles` shows ciphertext for the documented field list; app round-trips correctly; key rotation procedure documented. *(EV-P8-07/08; `scripts/rotate_pii_key.py`.)*
- [x] Delete-my-data: full cascade verified by row-count assertions; repeat call idempotent. *(EV-P8-06, 7-table cascade incl. cancelling an in-flight generation first.)*
- [x] Nightly link job (run manually): a seeded dead link gets flagged and the saved plan shows the flag on next load. *(EV-P8-09; `scripts/run_nightly_jobs.py` for the manual trigger.)*
- [x] `pip-audit`/`pnpm audit` clean or documented exceptions; CI green including new tests. *(2 pinned-dep exceptions each side, documented in PROGRESS.md's Phase 8 entry.)*

## 7 · Guardrails & anti-goals
Auth never gates planning — any flow that forces login before a plan is a bug. No email/notification infra this phase (in-app flags only). Admin page is internal-quality, not consumer design — don't spend design budget there. Don't build price-watch/WhatsApp features (explicit product Phase-2 non-goals for us). Encryption keys via env only; no key material in repo.

## 8 · Phase evaluation
Run `Docs/evals.md` §P8 (EV-P8-01…11) once this phase is implemented. **Done (2026-07-19)** — `backend/tests/test_p8_hardening.py`, 27 passing tests, all `@pytest.mark.ec(...)`-tagged; see PROGRESS.md's Phase 8 entry for the full verify-command list and known debt (a pre-existing, unrelated `coverage_check.py` gap from Phase 6/7).

## 9 · On completion
PROGRESS.md entry ✅, repo green (backend 305 tests, frontend 62 unit + 33 e2e) ✅. Commits: not made by this session — left for the user/operator to review and commit.

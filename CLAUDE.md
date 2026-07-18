# Multi-agent Rajasthan Travel Planner — working notes for AI sessions

## Orientation (read in this order)
1. `Docs/problemstatement1.md` — scope, source of truth for product behavior.
2. `Docs/architecture.md` — 16-domain KB strategy, FastAPI + hand-rolled orchestrator (no LangChain-class frameworks), Next.js frontend. Wins on conflict with phase files.
3. `Docs/Implementation plan/PROGRESS.md` — **the only session-to-session ledger. Read the newest entries first; append (never rewrite) an entry when you finish meaningful work.** Phases 0–5 are complete AND have passed a dedicated adversarial review/hardening pass (2026-07-18, commit `a0ec4e3`) — see that entry for every bug fixed and the consciously-documented remaining debt.
4. `Docs/edgecase.md` (EC-*/INV-* oracle) + `Docs/evals.md` (EV-P\<phase\>-\<nn\> runnable evals) — the authoritative testing spec; each phase file's §8 means "run evals.md §P\<N\>".

## Hard constraints
- LLM budget: Groq free tier (`llama-3.3-70b-versatile`) for worker agents; ~$5 OpenAI total, reserved for the Taste Critic (`gpt-4o-mini`, ≤$0.05/plan). Never burn app quota on dev-time work — use the offline capture/author scripts (below) instead of live recording.
- All KB data from the free public internet; no paid vendors. Backend and frontend strictly separate.
- Dial polarity (contract-wide): `luxury_authenticity_dial` 0=luxury, 10=authenticity; `iconic_offbeat_dial` 0=iconic, 10=offbeat. Verified consistent everywhere as of `a0ec4e3` — keep it that way.

## Verify commands (backend/, all replay-mode, zero network)
```bash
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/travel_planner_test LLM_MODE=replay \
  .venv/bin/pytest tests/ -q \
  --deselect tests/test_p0_08_infra.py::test_p0_08_infra \
  --deselect tests/test_p0_04_05_ts_drift.py::test_p0_04_drift   # 278 passed as of a0ec4e3

DATABASE_URL=... LLM_MODE=replay .venv/bin/python3 evals/coverage_check.py  # must stay green (S1 100%)
.venv/bin/ruff check app evals scripts tests   # clean except 5 pre-existing C901s
DATABASE_URL=... .venv/bin/mypy app            # clean
.venv/bin/python3 scripts/check_prompt_manifest.py
```
Postgres runs via `backend/docker-compose` (container `backend-postgres-1`). Never run two DB-touching pytest invocations concurrently — they truncate the same test DB and poison each other.

## Rules this repo has learned the hard way (violating these caused real bugs)
1. **Tests driving the engine MUST inject `bus=`, `gateway=`, `session_factory=`, and (if VERIFY is reached) `http_client_factory=` explicitly.** The `get_default_bus()`/`get_default_gateway()` fallbacks route through an app-global engine whose asyncpg pool binds to whichever event loop touched it first; pytest-asyncio 1.x gives every test its own loop, so the fallback dies at suite depth with "Event loop is closed". Never use `asyncio.run()` inside a test for the same reason.
2. **Any behavior change that alters an LLM call payload invalidates content-hash fixtures** (`tests/fixtures/llm/`). Re-record offline — never live — with the two-pass cycle, AFTER all behavior changes are final:
   ```bash
   python scripts/capture_golden_payloads.py && python scripts/author_golden_fixtures.py
   python scripts/capture_golden_payloads.py route_search,itinerary,stays,transport,food,budget && python scripts/author_golden_fixtures.py
   ```
   (Second pass exists because critic/compose payloads embed other agents' real narrated output.) Payload-affecting changes include: scoring/ranking, KB fixture rows (even additive — aggregates like `annotate_schedulable_units` feed payloads), nights allocation, arbitration math.
3. **Determinism (INV-4):** every DAL SELECT that feeds ranking/selection needs an explicit `ORDER BY`; never `list(set(...))` or set-iteration tie-breaks in anything user-visible or payload-feeding (use `sorted()`/`Counter`).
4. **Exclusion conventions:** every DAL search must filter BOTH `defunct.is_(False)` and `quarantined.is_(False)` (the ingestion tombstone job sets the *column*; `tier="defunct"` is only a legacy fixture convention).
5. **Green tests ≠ done.** This repo has repeatedly found vacuous tests (bare `pass`, swallowed exceptions) and mutually-cancelling bugs that kept tests green. When auditing, check that assertions can actually fail, and run one real end-to-end smoke with eyeballed output for any new multi-agent data flow (pydantic round-trips silently drop untyped fields).
6. **Pipeline re-entry must reset per-run state** — `Blackboard.reset_for_reentry()` exists for exactly this; call it before transitioning a terminal-state trip back into the pipeline.

## Current status (as of commit a0ec4e3, 2026-07-18)
- Phases 0–5 built, evals-gated, reviewed, hardened. 278 tests green; coverage gate green (69 EC ids, S1 100%, S2 34/34).
- Not built yet: Phase 6 (frontend foundation), 7 (signature experiences), 8 (exports/auth/hardening), 9 (system-level & live evaluation).
- Known debt worth reading before touching orchestrator/LLM code: PROGRESS.md → "Phase 0–5 Adversarial Review & Hardening" → *Known debt* (crash-resume token double-spend outside SECTION_BUILD, hallucination-gate heuristic limits, live SSE tail closing at `done`, sparse-city nights vs schedulable units, stale content-addressed fixture files awaiting a prune).
- 13 S2 edge cases waived in `backend/evals/waivers.yaml` (expiry 2026-08-31) — close with real code, don't re-badge.

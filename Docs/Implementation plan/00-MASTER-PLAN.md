# Master Implementation Plan — Rajasthan Multi-Agent Travel Planner

**Executor:** Gemini 3.1 Pro (high) inside Antigravity, fed **one phase file at a time**.
**Authoritative context (always in the repo, always readable):** `Docs/problemstatement1.md` (what we build) and `Docs/architecture.md` (how we build it). If a phase file ever conflicts with `architecture.md`, **architecture.md wins**.

---

## How to run a phase (operator instructions)

1. Open the repo in Antigravity. Start a **fresh session** per phase.
2. Feed the agent exactly one file: `Docs/Implementation plan/phase-N-*.md`.
3. The agent must read, in order: the phase file → `Docs/Implementation plan/PROGRESS.md` → the sections of `architecture.md` / `problemstatement1.md` the phase file cites.
4. The phase is **done only when every Acceptance Criterion in §6 of the phase file passes** — these are runnable commands/tests, not vibes.
5. On completion the agent appends a dated entry to `PROGRESS.md` (template inside that file) and leaves the repo green (`pytest`, `ruff`, `mypy`, `pnpm build` — whichever exist by that phase).
6. Do not start phase N+1 in the same session. Do not let the agent "get ahead" into later phases' scope.

> **Evaluations:** `Docs/edgecase.md` (EC-*/INV-* catalog) and `Docs/evals.md` (runnable per-phase EV-P<phase>-<nn> tables, the actual gate — see its §0.5) now both exist; each phase file's §8 points to its `evals.md` section instead of the old placeholder. A phase's own Acceptance Criteria (§6) still apply but no longer are the *only* gate — `evals.md` §0.5's rule (100% S1, ≥90% S2) governs, enforced mechanically by `backend/evals/coverage_check.py`. As of 2026-07-16, Phases 0-3 are fully coverage-gate-green (96/96 tests, 36 EC ids, 0 S1 failures); Phases 4-9 are not yet built.

---

## Phase index

| # | File | Delivers | Depends on |
|---|---|---|---|
| 0 | `phase-0-foundations-and-contracts.md` | Monorepo scaffold, tooling, Docker, **the Section-5 + PlanDocument schema contract** (Pydantic → JSON Schema → TS types), CI with drift check | — |
| 1 | `phase-1-database-and-dal.md` | Postgres/pgvector schema (all 16-domain KB tables + app tables), migrations, local embeddings, **Data Access Layer** with hybrid retrieval + deterministic taste scoring, hand-curated seed fixture | 0 |
| 2 | `phase-2-ingestion-and-kb.md` | Scraper framework (polite, raw-first), Tier-1/2 sources + minimal Tier-3, entity resolution, offline LLM enrichment, **seeded KB for 8 destinations**, query-bank v0 coverage | 1 |
| 3 | `phase-3-llm-layer-and-orchestrator.md` | Groq/OpenAI client abstraction, **token budgeter**, fixture record/replay, prompt-file convention, **orchestrator state machine + blackboard + SSE**, trip API endpoints | 1 |
| 4 | `phase-4-core-planning-agents.md` | Intent, Clarification, Profile, Routing, Itinerary, Composer v1 → **first end-to-end streamed plan** with hallucination gate | 2, 3 |
| 5 | `phase-5-full-agent-roster.md` | Stays, Transport (mode matrix), Food, Experiences, Local Intelligence, Budget agents; **Taste Critic (OpenAI)**; **Verification Agent**; revision loop with diffs | 4 |
| 6 | `phase-6-frontend-foundation.md` | Next.js app, **design-token system (the Rajasthan design language)**, themed component library, generated API types, SSE hook, dev gallery | 0 (types), parallel to 4–5 |
| 7 | `phase-7-signature-experiences.md` | The five signature screens: landing/intake, clarify cards, **agent theatre**, plan document with Why-expandables + map, personality card; detail panel; revision chat | 5, 6 |
| 8 | `phase-8-exports-auth-hardening.md` | PDF/.ics/share, guest + social auth, admin observability page, rate limiting, PII encryption, nightly re-verification job | 7 |
| 9 | `phase-9-evaluation-and-launch.md` | Golden-trip eval harness, 150+ query bank in CI, metrics instrumentation (§12), deployment runbook, launch checklist | 8 |

Phases 4–5 (backend) and 6 (frontend) may be interleaved by the operator, but each phase still runs in its own session against its own file.

---

## Global conventions (apply to every phase)

- **Non-negotiable principles** (from `architecture.md` §1): code over tokens · data-first, LLM-second · one schema contract · provenance on every fact · graceful degradation.
- **LLM constraints (hard):** Groq free tier `llama-3.3-70b-versatile` — 30 req/min, 1K req/day, 12K tokens/min, 100K tokens/day. OpenAI budget ≈ $5 total, reserved for the Taste Critic (`gpt-4o-mini`). **Tests and CI never call live LLMs** — always the fixture replay layer (Phase 3).
- **Groq/OpenAI budgets are the app's, not the operator's:** they exist to serve the live product (ingestion pipelines, worker agents, the Taste Critic), not one-off dev-time chores. One-off KB enrichment/backfill/rewrite tasks driven by whoever is operating a session (Claude Code, Gemini in Antigravity, etc.) should default to that assistant doing the work directly — writing straight to the DB — rather than routing bulk work through Groq/OpenAI and eating into the app's dedicated daily quota. Decided 2026-07-16 after a session used Groq for bulk `taste_tags` backfill by default; redirected to the operating assistant doing it directly instead.
- **Forbidden:** LangChain/CrewAI/AutoGen (hand-rolled orchestrator only); Redis or extra infra unless a phase names it; inventing Rajasthan facts — every KB row needs a real `source_url`; committing secrets (use `.env`, keep `.env.example` current).
- **Style:** typed Python (mypy-clean), Pydantic v2 models at every boundary, small pure functions for scoring/packing logic (unit-testable), conventional commits (`feat(phase-2): …`).
- **Env vars (accumulate in `.env.example`):** `DATABASE_URL`, `GROQ_API_KEY`, `OPENAI_API_KEY`, `GOOGLE_PLACES_API_KEY`, `EBIRD_API_KEY`, `LLM_MODE` (`live|record|replay`), plus per-phase additions.
- **PROGRESS.md protocol:** `Docs/Implementation plan/PROGRESS.md` is the running ledger between sessions. Each phase appends: date, phase, what shipped, deviations from plan (with reasons), known debt, exact commands to verify. Never rewrite history there.

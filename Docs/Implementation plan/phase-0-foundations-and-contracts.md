# Phase 0 — Foundations & the Schema Contract

> You are Gemini 3.1 Pro (high) in Antigravity, implementing Phase 0 of 9. Read this file fully, then `Docs/Implementation plan/PROGRESS.md`, then the cited sections of `Docs/architecture.md` and `Docs/problemstatement1.md` (both in this repo). Definition of done = every box in §6.

## 1 · Context capsule

**Product:** a "personal travel designer for Rajasthan" — user describes a trip in natural language; a multi-agent backend (FastAPI, orchestrator state machine, KB-grounded agents on Groq + an OpenAI Taste Critic) produces a personalised, fully-reasoned, link-verified itinerary streamed to a world-class Next.js frontend. Frontend and backend are **fully separate apps** over a versioned REST+SSE API.

**Principles that shape this phase:** *the schema is the contract* — the traveller variable model (problem statement §5) and the plan document (problem statement §8) are encoded **once** as Pydantic models, exported to JSON Schema, and compiled to TypeScript. Both apps and every future agent build against these types. Getting this right now prevents drift forever.

## 2 · Starting state

Empty repo except `Docs/`. Nothing else exists. No git history assumed — run `git init` if needed.

## 3 · Objective & scope

**In:** monorepo scaffold, backend & frontend tooling, Docker Compose, the two contract schemas + KB entity envelope, schema export → TS generation pipeline, CI with schema-drift check, `.env.example`, health endpoint.
**Out (do NOT build):** database tables (Phase 1), scrapers (2), LLM code (3), agents (4–5), real UI (6–7). The frontend here is a bare scaffold that exists so generated types have a home and `tsc` runs in CI.

## 4 · Tasks

### 4.1 Repo scaffold
Create the layout from `architecture.md` §7 (backend/{app/{api,orchestrator,agents,dal,llm,models,prompts},ingestion/{sources,normalize},evals,alembic}, frontend/{app,components,lib,design}, plus `shared/schemas/` for exported JSON Schema). Add root `README.md` (3 paragraphs: what, stack, how to run), `.gitignore` (Python + Node + `.env` + `data/raw/`), `.editorconfig`.

### 4.2 Backend tooling
- Python 3.12, **uv** for dependency management (`pyproject.toml`): `fastapi`, `uvicorn[standard]`, `pydantic>=2.7`, `pydantic-settings`, `sqlalchemy>=2`, `alembic`, `httpx`, `pytest`, `pytest-asyncio`, `ruff`, `mypy`.
- `backend/app/main.py`: FastAPI app factory, `/healthz` returning `{status, version, git_sha}`.
- `backend/app/settings.py`: pydantic-settings class reading the env vars listed in the master plan; fail fast on missing `DATABASE_URL` only (LLM keys optional until Phase 3).
- `ruff.toml` + mypy strict-ish config (`disallow_untyped_defs = true` for `app/`).

### 4.3 Frontend scaffold (minimal)
`create-next-app` (Next 15, App Router, TS, Tailwind v4, pnpm). One placeholder page. `frontend/lib/types/` reserved for generated types. No design work — that's Phase 6.

### 4.4 Docker Compose
`backend/docker-compose.yml`: `postgres` (image `pgvector/pgvector:pg16`, healthcheck), `api` (uvicorn, depends_on postgres healthy), `worker` (same image, sleep-loop placeholder until Phase 2). Volumes for pg data and `data/raw/`.

### 4.5 The contract models (the heart of this phase)
All in `backend/app/models/`:

**a) `traveller.py` — the Section-5 schema.** Transcribe problem-statement §5 *completely* (§5.1–§5.7, every variable in those tables). Structure:
```python
class Provenance(str, Enum): explicit; inferred; unknown
class Slot(BaseModel, Generic[T]):        # every leaf is a Slot
    value: T | None = None
    status: Provenance = Provenance.unknown
    confidence: float | None = None       # required when status == inferred
class TripFundamentals(BaseModel): ...    # §5.1
class PartyProfile(BaseModel): ...        # §5.2 (incl. solo_female_mode, occasion, mobility)
class BudgetProfile(BaseModel): ...       # §5.3
class TasteProfile(BaseModel):            # §5.4 — interest_weights: dict[Interest, int 0–10]; dials as 0–10 ints
class AccommodationPrefs(BaseModel): ...  # §5.5
class TransportPrefs(BaseModel): ...      # §5.6 (incl. max_drive_hours_per_day, road_trip_appetite)
class ContextualInputs(BaseModel): ...    # §5.7 (system-gathered, user-confirmable)
class TravellerProfile(BaseModel):        # aggregates all groups + schema_version: Literal["1"]
```
Enums for every closed set (Interest, StayCharacter, DietaryProfile, IntercityMode, BudgetStyle, PaceLevel…). Docstrings on every field copied/condensed from the "why it matters" columns — they become UI tooltips later.

**b) `plan.py` — the PlanDocument.** Mirror problem-statement §8 exactly: `TripAtAGlance`, `ReasoningLayer` (incl. `rejected_options[]`), `Day` (time-blocked `Activity` items with duration/price/booking link/accessibility/meal slots/fatigue score), `StayRecommendation` (+ cheaper & splurge alternates, runner_up), `LogisticsDossier` (legs + deadline-ordered `BookingChecklistItem[]`), `BudgetLedger`, `PracticalCompanion`, `Contingencies`, `plan_version: int`. Shared node envelope on every recommendation-bearing model:
```python
class NodeMeta(BaseModel):
    rationale: str | None; links: list[Link]; confidence: float | None
    verification: Verification | None     # {status: verified|stale|unverified|dead, checked_at}
    kb_ids: list[str]                     # every referenced entity MUST carry its KB id (hallucination gate, Phase 4)
```

**c) `kb.py` — EntityEnvelope** (per `architecture.md` §3.1): `id, name, geo (lat/lon), city_id/region_id, description, taste_tags: list[WeightedTag], media, source_url, fetched_at, confidence` — base class for Phase-1 KB models.

### 4.6 Schema export & TS generation
- `backend/scripts/export_schemas.py` → writes `TravellerProfile.schema.json`, `PlanDocument.schema.json` to `shared/schemas/`.
- Frontend: `pnpm gen:types` runs `json-schema-to-typescript` → `frontend/lib/types/{traveller,plan}.ts`. Commit generated output.

### 4.7 CI (GitHub Actions, `.github/workflows/ci.yml`)
Jobs: backend (ruff, mypy, pytest), frontend (pnpm install, gen:types, tsc --noEmit, next build), **schema-drift** (run export + gen:types, then `git diff --exit-code` — regenerated artifacts must match committed ones).

### 4.8 Tests
`backend/tests/test_contract.py`: round-trip a fully-populated TravellerProfile and PlanDocument through JSON; assert every §5 variable group is present; assert `Slot` rejects `inferred` without confidence (validator); assert exported schema files parse as valid JSON Schema.

## 5 · Deliverables
Everything in §4, plus a first `PROGRESS.md` entry.

## 6 · Acceptance criteria (all must pass)
- [ ] `docker compose -f backend/docker-compose.yml up -d` → postgres healthy; `curl localhost:8000/healthz` returns 200 (api run via uvicorn locally or compose).
- [ ] `uv run pytest` green; `uv run ruff check .` and `uv run mypy app` clean.
- [ ] `pnpm -C frontend build` succeeds; `frontend/lib/types/*.ts` exist and are imported by at least one placeholder file (proves they compile).
- [ ] Schema-drift job: running export + gen:types produces zero git diff.
- [ ] Grep test: every variable named in problem-statement §5 tables appears in `traveller.py` (spot-check at minimum: `date_flexibility`, `open_jaw`, `solo_female_mode`, `splurge_priorities`, `iconic_offbeat_dial`, `one_splurge_night`, `max_drive_hours_per_day`, `street_food_adventurousness`).
- [ ] `.env.example` lists all master-plan env vars; `.env` is gitignored.

## 7 · Guardrails & anti-goals
No database models/migrations yet (envelope is a plain Pydantic base). No LLM SDKs installed. No UI beyond scaffold. Don't "improve" the schema beyond §5/§8 — additions require a comment `# extension:` with justification. Keep the generic `Slot[T]` JSON-Schema-friendly (test the export — generics can produce ugly schemas; if so, use a documented flattening strategy).

## 8 · Phase evaluation
Run `Docs/evals.md` §P0. Phase 0 owns no EC ids (contract-integrity phase only). Gate status as of 2026-07-16: green — see `PROGRESS.md`'s Phase 0 entries.

## 9 · On completion
Append the PROGRESS.md entry (template inside that file), commit with `feat(phase-0): …` messages, leave the repo green.

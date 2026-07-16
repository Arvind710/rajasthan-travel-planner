# Phase 3 — LLM Layer, Token Budgeter & Orchestrator Spine

> You are Gemini 3.1 Pro (high) in Antigravity, implementing Phase 3 of 9. Read this file, then `PROGRESS.md`, then `Docs/architecture.md` §4.2–§4.5. Definition of done = every box in §6.

## 1 · Context capsule

The planning plane is an explicit, resumable **state machine** (hand-rolled — LangChain-class frameworks are forbidden) over a typed **Blackboard**, emitting SSE events the frontend renders as "agent theatre". LLM access is brutally constrained: Groq free tier (`llama-3.3-70b-versatile`: 30 RPM / 1K RPD / **12K TPM** / 100K TPD) + ~$5 OpenAI for the critic. This phase builds the machinery that makes those limits survivable: one LLM gateway with a token budgeter, JSON-mode enforcement, fixture record/replay, and the orchestrator + SSE + trip API. **No real agents yet** — the machine runs with stub agents.

## 2 · Starting state

Phases 0–2 shipped: contracts, KB with 8 destinations, DAL, ingestion (with a thin offline LLM helper in `ingestion/enrich/llm.py` to be consolidated into this phase's client).

## 3 · Objective & scope

**In:** `app/llm/` gateway (Groq + OpenAI adapters, budgeter, fixtures, logging), prompt-file convention, `app/orchestrator/` (blackboard, state machine, checkpoints, resume, SSE bus, failure policies), trip API endpoints, stub agents proving the loop end-to-end.
**Out:** real agent logic (Phases 4–5), frontend consumption (6–7).

## 4 · Tasks

### 4.1 LLM gateway (`app/llm/`)
```python
async def call(*, agent: str, prompt_id: str, payload: dict,
               output_schema: type[BaseModel], tier: ModelTier,   # tier: GROQ_70B | GROQ_8B | OPENAI_MINI
               max_output_tokens: int) -> LLMResult[BaseModel]
```
- **Adapters:** Groq (`llama-3.3-70b-versatile`, fallback `llama-3.1-8b-instant`) and OpenAI (`gpt-4o-mini`), both JSON-mode; on schema-invalid output → one repair attempt (re-prompt with validation errors) → then `LLMSchemaError`.
- **Token budgeter:** async token-bucket per provider — Groq soft caps **28 RPM / 11K TPM / 950 RPD / 95K TPD** (config). `await budgeter.acquire(estimated_tokens)` blocks until safe; estimation via tiktoken-style count of rendered prompt + `max_output_tokens`. Daily counters persisted (survive restarts). Injectable clock for tests.
- **Fixture layer:** `LLM_MODE=live|record|replay` (env). Key = sha256(prompt_id, prompt_version, canonical-JSON payload, tier). Store: `backend/tests/fixtures/llm/{agent}/{key}.json`. `replay` on a missing key raises `FixtureMissing` (tests must never silently go live). **pytest forces replay via env in `conftest.py`.**
- **Logging:** every call → `llm_calls` row (agent, prompt_id+version, tier, tokens in/out, latency, est. cost, fixture_hit, error).
- Consolidate `ingestion/enrich/llm.py` to use this gateway (delete the thin version).

### 4.2 Prompt convention (`app/prompts/`)
`{agent}/{prompt_id}.v{N}.md` with YAML frontmatter: `tier`, `max_output_tokens`, `output_schema` (dotted path), `description`. Jinja2 body; loader validates frontmatter and renders payload. Bumping content = new version file (old versions kept — fixture keys embed the version).

### 4.3 Blackboard & state machine (`app/orchestrator/`)
- `Blackboard(BaseModel)`: trip_id, `profile: TravellerProfile`, conversation transcript, `candidates` (per-domain shortlists), `route`, `draft_plan: PlanDocument | None`, `ledger`, `critic_findings`, `verification`, `state`, `state_history`, `token_spend`.
- Engine: states exactly `INTAKE → CLARIFY(≤2 rounds) → PROFILE_FREEZE → ROUTE_SEARCH → SECTION_BUILD (itinerary|stays|transport|food|experiences) → BUDGET_RECONCILE → CRITIC_LOOP(≤2) → VERIFY → COMPOSE → DONE | FAILED`. Each state = an async handler class with `run(bb) -> StateResult` (registered in a table, not if/else chains). `CLARIFY` is a **wait-state**: emits questions, checkpoints, suspends until a user message arrives.
- **Checkpointing:** blackboard JSON → `plans.blackboard` after every state; `resume(trip_id)` reconstructs and continues from last completed state (crash-safe).
- **Revision entry:** `apply_revision(trip_id, message)` maps edit intents to re-entry states (mapping table filled in Phase 5; stub returns `SECTION_BUILD`).
- **Failure policy table** (per `architecture.md` §4.2): Groq 429 → budgeter queue + `agent_status` "still thinking"; provider down → 3× backoff then degrade path per state (e.g., skip CRITIC_LOOP, mark plan `unreviewed`); any state exceeding its wall-clock budget → degrade or FAILED with a user-readable error event. Encode as data (`STATE_POLICIES` dict), not scattered try/except.

### 4.4 SSE & API (`app/api/`)
Event types (Pydantic, documented in `shared/schemas/events.schema.json`): `agent_status {agent, city?, message}`, `question {round, questions[]}`, `section_ready {path, content}`, `plan_delta {json_patch}`, `done {plan_version}`, `error {code, message, recoverable}`. Heartbeat comment every 15 s.
Endpoints (per `architecture.md` §4.5): `POST /api/v1/trips` (first NL message → creates trip, starts machine as background task), `GET /trips/{id}/stream` (SSE; supports reconnect via `Last-Event-ID` replaying from the event log), `POST /trips/{id}/messages` (answers/revisions; resumes wait-states), `PUT /trips/{id}/profile` (panel merge), `GET /trips/{id}/plan`, `GET /meta/schema`. Persist emitted events (`agent_traces`) so streams are replayable.

### 4.5 Stub agents + demo script
Stub handlers for every state: burn realistic fake latency, call the gateway once each with a trivial prompt (so budgeter/fixtures are exercised), write placeholder content into the blackboard. `scripts/demo_run.py`: creates a trip, prints the SSE stream, answers one clarify round automatically, ends with a stub PlanDocument.

## 5 · Deliverables
LLM gateway + budgeter + fixtures, prompt loader, orchestrator engine + policies, SSE + endpoints, stub agents, demo script, tests, PROGRESS.md entry.

## 6 · Acceptance criteria
- [ ] `LLM_MODE=replay pytest` green with **zero network calls** (assert via a socket-blocking test fixture).
- [ ] Budgeter unit tests (fake clock): 40 queued calls of 1K tokens each never exceed 11K in any 60-s window nor 28 requests/min; daily cap halts with `BudgetExhausted`; counters survive a simulated restart.
- [ ] JSON-repair path test: adapter returning invalid JSON once → repaired; twice → `LLMSchemaError` and the state's failure policy triggers (visible `error`/degrade event).
- [ ] `python scripts/demo_run.py` (replay mode): full INTAKE→DONE run streaming ≥ 8 SSE events in correct order, including a `question` wait + resume on answer.
- [ ] Kill-and-resume test: terminate mid `SECTION_BUILD`; `resume(trip_id)` completes from the checkpoint without re-running completed states (assert via state_history).
- [ ] SSE reconnect with `Last-Event-ID` replays missed events (test with two sequential client connections).
- [ ] Every gateway call in the demo run appears in `llm_calls` with token counts and prompt version.
- [ ] `ingestion/enrich` now routes through the gateway (old helper deleted).

## 7 · Guardrails & anti-goals
No LangChain/LlamaIndex/CrewAI/AutoGen imports (add a CI grep guard). No real agent logic — stubs stay dumb. No Redis/queues — asyncio background tasks + Postgres persistence. Never hardcode model names outside config. Do not weaken the pytest replay-only rule "to make a test pass".

## 8 · Phase evaluation
Run `Docs/evals.md` §P3 (EV-P3-01…17). Gate status as of 2026-07-16: green — 51/51 tests passing, `coverage_check.py` clean for this phase's EC-F-*/EC-A-06-07/EC-B-03/EC-I-10 ids. See `PROGRESS.md`'s "Phase 3 Evals" entry.

## 9 · On completion
PROGRESS.md entry, commits, repo green.

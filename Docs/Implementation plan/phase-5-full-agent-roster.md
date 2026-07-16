# Phase 5 — Full Agent Roster, Taste Critic & Verification

> You are Gemini 3.1 Pro (high) in Antigravity, implementing Phase 5 of 9. Read this file, then `PROGRESS.md`, then `Docs/architecture.md` §4.3–§4.4 and problem-statement §7, §8, §9. Definition of done = every box in §6.

## 1 · Context capsule

Same architecture as Phase 4: deterministic cores + one budgeted LLM step each. Two special agents close the quality loop: the **Taste Critic** (the ONLY OpenAI consumer — `gpt-4o-mini`, ~$0.002/pass, budget $5 total) adversarially reviews drafts against the frozen profile; the **Verification Agent** (pure code) fact-checks every link before anything ships. Nothing unverified ships unflagged — degraded confidence is visible, never silent.

## 2 · Starting state

Phases 0–4 shipped. End-to-end plan works with days + routing + rationale; stays/transport/food/experiences/budget sections are `pending` placeholders; CRITIC_LOOP and VERIFY states are stubs.

## 3 · Objective & scope

**In:** Accommodation, Transport & Logistics, Food & Dining, Experiences, Local Intelligence, Budget agents; Taste Critic with revision routing (≤2 loops); Verification Agent; the user-facing revision loop (§6.4) with diffs; golden trips extended to full-document assertions.
**Out:** frontend, exports, auth, nightly jobs.

## 4 · Tasks

### 4.1 Accommodation Agent (`app/agents/stays.py`)
Deterministic: per city, `dal.stays.search` with hard filters (budget band/night from BudgetProfile bands, must-have amenities incl. pool for Mar–Jun trips, accessibility ⇒ lift/ground-floor, location prefs) → taste-rank → top pick + one cheaper + one splurge + runner-up. **One-splurge-night logic:** if flagged (or budget style = mixed), find the max-value single-night upgrade within ledger headroom and propose it explicitly. LLM step (`stays/justify.v1`, batched one call for all cities, ~1.2K): "why this beat the runner-up" per city, from structured score deltas only. Output per problem-statement §8.4 (direct link + ≥1 OTA link, price band + timestamp, cancellation note, room-type advice from taste tags, neighbourhood note).

### 4.2 Transport & Logistics Agent (`app/agents/transport.py`)
Deterministic: for each leg call `dal.transport.recommend_mode` (D12 matrix) + assemble specifics from KB (train numbers/classes with booking-window warnings, car-with-driver day-rate estimate, scenic-route stop suggestions when road_trip_appetite high, arrival/departure buffers, red-eye guard). Intra-city defaults per city (metro/auto/Uber availability from KB). Build the **deadline-ordered booking checklist** (§8.5): every bookable item gets `book_by` (train windows, Ranthambore 90-day zones, balloon slots) sorted ascending. LLM step (`transport/tradeoffs.v1`, 1 call ~800): the mode trade-off prose per leg from the matrix's reasoning fields.

### 4.3 Food & Dining Agent (`app/agents/food.py`)
Deterministic: dietary hard-filter first (Jain/veg/vegan/halal reliability flags — a violation here is a bug, not a preference miss), then taste + street-adventurousness (1–5 gates street stalls vs sit-down), meal-slot assignment near each day's geography (no cross-town lunch detours), signature-dish matching from `dishes`, one "legendary institution" per city where it exists (LMB-class). LLM step (`food/curate.v1`, batched per trip, ~1K): curation notes + dish descriptions from KB fields.

### 4.4 Experiences Agent (`app/agents/experiences.py`)
Deterministic: taste-vector match over `experiences` + `royal_experiences` + `viewpoints`, ethics filter absolute (no elephant rides — jeep alternative auto-suggested; camel operators must carry welfare tag), occasion triggers (honeymoon ⇒ private-dinner/Jag-Mandir-class options surfaced), booking-window items feed the checklist. Fills itinerary free slots only with profile-consistent options (never over-packs; respects protected blocks). No dedicated LLM call — descriptions ride along in itinerary/composer narration.

### 4.5 Local Intelligence Agent (`app/agents/local_intel.py`)
Pure code: for the travel window pull events (aligned festivals → flag as opportunity with price warning; conflicting ⇒ reroute suggestion), climate normals + heat/monsoon/fog advisories, park closures, scam patterns per routed city, solo-female notes when flagged. Writes `bb.local_context` consumed by itinerary/transport/composer; also emits intake-time hard seasonal warnings (May desert etc. — reinforcing the Phase-4 clarify warning).

### 4.6 Budget Agent (`app/agents/budget.py`)
Pure code: ledger per §8.6 — allocate by splurge philosophy (non-uniform), ingest per-agent price estimates, contingency 10%, per-day burn, cash-vs-card note (rural legs ⇒ cash warning). **Conflict arbitration:** if section picks exceed cap → generate trade-off proposals from cheapest-swap analysis ("drop 1 desert-camp night ⇒ funds Lake Palace dinner") and re-invoke the affected agent with a tightened band (max 2 iterations). LLM step (`budget/phrase.v1`, 1 call ~600): phrase the ledger summary + top 3 cut/upgrade levers.

### 4.7 Taste Critic Agent (`app/agents/critic.py`) — OpenAI
Input: frozen profile + full draft + rubric. Rubric dimensions (score 1–5 + findings): personalisation (would this exact plan fit anyone else?), pacing & fatigue realism, narrative arc, constraint compliance, specificity (generic-tour smell), budget-philosophy fit, taste-dial consistency (hotel character vs authenticity dial). Output schema: `[{dimension, score, issue, severity: blocker|major|minor, target_path, suggested_fix}]`. Orchestrator routes findings: `target_path` → owning agent re-runs **only that section** with the finding attached (≤2 CRITIC_LOOP iterations; blockers must clear, majors best-effort, minors logged). Prompt `critic/review.v1`, OPENAI_MINI, ~6K in / 1.5K out; per-run OpenAI spend logged and capped ($0.05/plan hard stop → degrade to `unreviewed` flag).

### 4.8 Verification Agent (`app/agents/verify.py`) — pure code
Async pool (10 concurrent, 8-s timeout, 1 retry): HEAD→GET every outgoing link in the document; classify `verified|redirected|dead`; dead links → replace with next-best KB alternative or strip + flag. Hours cross-check: activity times vs KB `open_on` (final safety net). Optional price re-check behind `ENABLE_OTA_SCRAPE` for top stay picks only (≤10 Playwright pages). Results → `verification_results` + `NodeMeta.verification` with timestamps ("price as of 12 Jul" flags per problem-statement §9.7). Wall-clock budget 15 s (excl. optional Playwright); on timeout ship `unverified` flags, never block.

### 4.9 Revision loop & diffs (`app/orchestrator/revise.py`)
Intent classifier for edit requests (`revise/classify.v1`, GROQ_8B, ~400 — cheap tier): swap_activity | change_hotel | adjust_pace | change_budget | add/remove_city | date_shift → re-entry state mapping (documented table). Recompute narrowest section; bump `plan_version`; compute JSON-diff → `plan_delta` SSE event so the UI shows exactly what changed. Composer v2: full-document assembly now that all sections are real (all Phase-4 `pending` placeholders eliminated), including Practical Companion (§8.7 from KB practical_intel + local context) and Contingencies (§8.8: rain-day alternates from indoor-tagged KB entities, heat rescheduling, monument-closed fallbacks).

### 4.10 Golden trips — full suite
Extend the 3 personas + add backpacker-solo-female and luxury personas (5 total). New deterministic assertions: dietary compliance 100%; every link verification-classified; checklist deadline-sorted with ≥1 booking-window warning when Ranthambore present; ledger sums correct & within band (or trade-off note present); ethics filter proof (elephant-ride absent, jeep alternative present when Amber included); critic loop runs ≤ 2 and blockers cleared; solo-female persona gets neighbourhood-vetted stays + safety notes; luxury persona surfaces ≥1 royal_experience.

## 5 · Deliverables
Six agents + critic + verifier + revision loop, Composer v2, extended golden suite + fixtures, PROGRESS.md entry.

## 6 · Acceptance criteria
- [ ] Full run (replay): every PlanDocument section from problem-statement §8.1–§8.8 populated — zero `pending` nodes (assert recursively).
- [ ] All 5 golden trips green, including every assertion in 4.10.
- [ ] Budget arbitration test: seed an over-cap draft → trade-off proposal generated → re-run lands within band, with the trade-off visible in reasoning.
- [ ] Critic integration test (fixtures): a planted generic day ("Day 3: visit forts, lunch, market") yields a specificity blocker → itinerary re-run → finding cleared on second pass.
- [ ] Verification test (mock HTTP): a dead hotel link → replaced-or-stripped + flagged; a slow endpoint → run completes ≤ 15 s with `unverified` flag; zero unclassified links in output.
- [ ] Revision test: "make day 4 lazier" → only day-4 (± adjacent transport) changes; `plan_delta` diff proves it; plan_version increments; ≤ 3 Groq calls consumed.
- [ ] Token audit: full plan ≤ 28 Groq calls / ≤ 50K tokens; OpenAI ≤ $0.01/plan in the fixture-recorded runs.
- [ ] `pytest`, `ruff`, `mypy`, CI green.

## 7 · Guardrails & anti-goals
OpenAI is for the critic + nothing else (CI grep: `OPENAI` usage only under `agents/critic`). Ethics filters are not configurable-off. Dietary violations fail tests, never ship as warnings. Verification never blocks a plan >15 s. Don't touch frontend. Affiliate/link ordering is taste-driven only — no reordering hooks.

## 8 · Phase evaluation
Run `Docs/evals.md` §P5 (Suites D/E/F/G + gate extras) once this phase is implemented. Not yet built as of 2026-07-16.

## 9 · On completion
PROGRESS.md entry (token + $ audit included), commits, repo green.

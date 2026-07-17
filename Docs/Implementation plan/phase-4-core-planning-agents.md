# Phase 4 — Core Planning Agents: First End-to-End Plan

> You are Gemini 3.1 Pro (high) in Antigravity, implementing Phase 4 of 9. Read this file, then `PROGRESS.md`, then `Docs/architecture.md` §4.3–§4.4 and problem-statement §6, §8, §9. Definition of done = every box in §6.

## 1 · Context capsule

Agents here are **deterministic code with one small LLM step**, never chat loops. The DAL supplies pre-scored candidates as compact JSON; the LLM extracts intent, phrases questions, justifies choices, writes prose — it never supplies facts. Hard constraints prune before anything ranks (problem statement §9). Per-plan budget: ≈ 20–28 Groq calls / 35–50K tokens total across ALL agents — every agent declares a token allowance and the Phase-3 budgeter enforces it. All development and tests run in `LLM_MODE=replay`; record fixtures deliberately, once, per prompt version.

## 2 · Starting state

Phases 0–3 shipped: contracts, KB (8 destinations, Jaipur+Udaipur richest), DAL with taste scoring + mode rules, LLM gateway + budgeter + fixtures, orchestrator with stub agents, SSE + trip API, demo script.

## 3 · Objective & scope

**In:** replace stubs for **Intent Extraction, Clarification, Traveller Profile, Destination & Routing, Itinerary, Composer v1**. One natural-language prompt → clarify round(s) → streamed coherent multi-day plan built entirely from KB entities, with rationale attached. Hallucination gate enforced.
**Out:** Stays/Transport/Food/Experiences/Budget agents, critic, verification (Phase 5 — Composer v1 leaves those PlanDocument sections marked `pending`), frontend.

## 4 · Tasks

### 4.1 Intent Extraction Agent (`app/agents/intent.py`)
Deterministic pre-pass: language detect, date normalization (`dateparser`; "late November", "8 days", flexible windows → `TripFundamentals`), currency/number extraction. LLM step (`intent/extract.v1`, GROQ_70B, ~1.5K tokens): free text + pre-pass hints → `TravellerProfile` with every filled leaf marked `explicit` or `inferred`+confidence; everything else `unknown`. Post-validate: inferred without confidence rejected; contradictions (e.g., "backpacker budget" + "only palace hotels") recorded on the blackboard as `tensions[]` for Clarification.

### 4.2 Clarification Agent (`app/agents/clarify.py`)
Deterministic core — **sensitivity table** (data file `app/agents/clarify_weights.py`): travel_dates 10, trip_duration 10, budget_total 9, mobility 9, party_composition 9, dietary 8, pace 7, interests_top3 7, origin_city 6, occasion 5, stay_character 5 … (cover every §5 group; comment each weight). Question selection: unknown/low-confidence slots × weight, take top ≤ 4 in round 1 (≤ 3 in round 2), **only if** the answer would materially change pruning/scoring (encode as `impacts` metadata per slot). Skip round 2 entirely if remaining information value < threshold. Seasonal hard warnings fire here (e.g., desert legs in May → warn during intake, per problem statement §13). LLM step (`clarify/phrase.v1`, GROQ_70B, ~800): phrase selected slots as friendly questions with quick-tap options + free text + "you decide"; inferred values become confirmations, not questions. "You decide" answers → persona defaults table (document defaults per persona from problem-statement §4) + a `defaults_applied[]` note surfaced later in the plan.

### 4.3 Traveller Profile Agent (`app/agents/profile.py`)
Pure code. Merge precedence: explicit answer > panel edit > inferred > default. Compute the **taste vector** (interest weights normalized to Σ=1, dials passed through) and hard-constraint set (budget cap, mobility, dietary, drive cap, dates). Freeze into `bb.profile_frozen`; any later mutation raises.

### 4.4 Destination & Routing Agent (`app/agents/routing.py`)
Deterministic: candidate destinations from KB scored by taste fit; enumerate feasible circuits (subsets ≤ 6 cities × orderings, pruned by: total road hours ≤ nights×daily cap, one-way circuits preferred when open-jaw allowed, park booking-window feasibility, min-nights-per-city by pace, ≤1 hotel change per 2 nights unless pace=packed). Score = Σ taste fit + festival alignment bonus − backtrack penalty − fatigue penalty. Nights allocation: proportional to city taste-fit × ideal-nights, integer-rounded with pace guard. Output top 3 `RouteCandidate`s with full numeric audit trail. LLM step (`routing/justify.v1`, ~1.2K): pick among top 3, write the why **and** the "rejected because" lines for §8.2 (e.g., "Bikaner dropped: +6 h driving for low-weighted interests") — selection constrained to the provided candidates (respond by candidate id).

### 4.5 Itinerary Agent (`app/agents/itinerary.py`)
Deterministic packer (pure functions, heavily tested):
- Day slots morning/afternoon/evening with clock times; activities from DAL (`open_on` filters closed days; duration + intra-city travel via distance heuristic).
- Rules, in order: hard constraints (hours, mobility-accessible only, park windows) → heat rule (Apr–Jun: outdoor 06:00–11:00 / indoor 12:00–16:00) → crowd curve (crowd-averse ⇒ Amber-class sites at opening) → golden hour (photo-tagged activities near sunrise/sunset via `astral`) → pace caps (relaxed ≤ 2 major/day) → **diversity & narrative arc** (no two consecutive fort-heavy days; trip arc build-up → peak → wind-down; day themes) → protected free blocks (labelled intentional) → daily fatigue score (walking km + stairs + drive h); exceeding threshold inserts recovery morning.
- Each placement records machine-readable `reasons[]` (rule ids + values) — raw material for rationale.
LLM step (`itinerary/narrate.v1`, one call per 2–3 days, ~1.5K each): day themes + warm rationale prose from `reasons[]` + story capsules (`dal.stories.attached_to`) — facts only from payload.

### 4.6 Composer v1 (`app/agents/composer.py`)
Assemble `PlanDocument`: at-a-glance (route map data, nights/city, trip theme one-liner), reasoning layer (routing justification + rejected options + per-day whys), days[] fully populated, stays/transport/food/budget sections = structured `pending` placeholders. Every entity reference carries `kb_ids` + links + provenance. LLM polish (`composer/section.v1`, ≤ 3 calls this phase): tone pass on at-a-glance + reasoning intro only. Emit `section_ready`/`plan_delta` SSE events progressively as sections land.

### 4.7 Hallucination gate (cross-cutting, `app/orchestrator/gates.py`)
Before COMPOSE completes: walk the PlanDocument; **every** named place/hotel/restaurant/activity node must resolve to a KB id (`kb_ids` non-empty, existing in DB). Violation → the offending LLM output is discarded, the deterministic fallback text is used, and a warning trace is logged. Gate failure is a test failure in golden trips.

### 4.8 Golden trips v0 (`evals/golden_trips/`)
Three scripted personas from problem-statement §4 with fixed inputs + recorded fixtures: (1) international first-timer couple, 9 days late Nov, mid-range+one splurge; (2) domestic weekender, Delhi, 3 days, packed pace; (3) multi-gen family with a senior (mobility limits) + Jain diet, 6 days. Deterministic assertions per trip: constraints satisfied (dates, budget band respected in route choice, mobility ⇒ no stair-heavy sites, Jain ⇒ pending-food note but no violating picks), zero closed-day placements, drive caps respected, hallucination gate clean, plan JSON validates against schema.

## 5 · Deliverables
Six real agents wired into the state machine (stubs deleted), gate, golden trips v0, recorded fixtures, updated demo script, PROGRESS.md entry.

## 6 · Acceptance criteria
- [x] `LLM_MODE=replay python scripts/demo_run.py --persona honeymoon` → INTAKE→DONE, streamed progressively; final PlanDocument has ≥ 4 fully-populated days with clock times, themes, rationale, KB-linked activities. (Verified: 5 days, real KB entities, `--persona` flag added.)
- [x] All three golden trips pass every deterministic assertion listed in 4.8. Ran as `pytest tests/test_p4_golden_trips.py` (this repo's convention: fixtures/data under `evals/`, actual pytest tests under `tests/` — see `evals/query_bank.yaml` + `tests/test_p2_10_query_bank.py` for precedent), not the literal `pytest evals/` path.
- [x] Clarification: honeymoon persona (rich input) triggers ≤ 4 questions round 1 / ≤ 3 round 2 (≤ 2 rounds total); a deliberately vague input ("plan me Rajasthan") still yields ≤ 4 round-1 questions with dates/duration/budget among them (a real tie-break bug was silently excluding budget until fixed — see PROGRESS.md); "you decide" answers produce a plan + `defaults_applied` notes.
- [x] Routing audit: for golden trip 2 (domestic_weekender), the chosen circuit's total road hours ≤ cap, and `rejected_options` names ≥ 1 city with a quantified reason.
- [x] Itinerary rules proven by unit tests: closed-day exclusion, heat rule (May trip ⇒ no outdoor 12–16 h), crowd-averse ⇒ Amber-class at opening slot, no-two-fort-days, fatigue-triggered recovery morning.
- [x] Token audit: demo run total ≤ 30K Groq tokens across ≤ 22 calls (read from `llm_calls`); no single agent exceeds its declared allowance. **Actual: 15 calls, 9,330 tokens.**
- [x] Hallucination-gate test: inject a fake hotel name into an LLM fixture → gate strips it and the run still completes (degraded, logged).

## 7 · Guardrails & anti-goals
No new LLM call sites beyond those specified (budget!). LLM never selects outside provided candidate ids. No stays/food/transport logic "while you're at it" — placeholders only. Don't record fixtures with live keys inside tests; use the explicit `scripts/record_fixtures.py` flow and commit them.

## 8 · Phase evaluation
Run `Docs/evals.md` §P4 (Suites A/B/C + gate extras) once this phase is implemented. **Done as of 2026-07-17** — `evals/coverage_check.py` (which itself had a real bug fixed this session: it was silently blind to every phase after P3 due to an evals.md format change) now checks 69 EC ids for Phase 4: 100% S1 pass, 100% S2 pass (13 of them via dated, specific waivers in `evals/waivers.yaml` — see PROGRESS.md for the exact list and follow-up plan).

## 9 · On completion
PROGRESS.md entry (include token-audit numbers), commits, repo green. **Done — see the `[2026-07-17] Phase 4 — Core Planning Agents ✅` entry in `Docs/Implementation plan/PROGRESS.md`, commit `8a7d8c0`.**

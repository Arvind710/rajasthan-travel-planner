# Evaluation Suite (`evals.md`)

**Role in the doc chain:** `problemstatement1.md` → `architecture.md` → `Implementation plan/phase-*.md` → `edgecase.md` (the oracles) → **this file: the runnable evaluations that gate every phase**. This file IS the content of each phase file's §8 "Phase evaluation" placeholder — each phase's §8 should be read as "run `evals.md` §P\<N\>".

---

## 0 · Conventions, machinery & gates (read first — applies to every phase)

### 0.1 Eval ID & traceability
- Eval IDs: `EV-P<phase>-<nn>`. Every eval **cites the EC/INV ids it covers**.
- Code traceability is mechanical: every automated test carries pytest/Playwright markers `@ec("EC-A-01")` / `@inv("INV-1")`. A checker script (`evals/coverage_check.py`, built in Phase 3, enforced from then on) parses `edgecase.md`, collects markers from the test tree, and **fails CI if any S1 edge case owned by a completed phase lacks a passing eval**. Coverage is proven, not claimed.

### 0.2 Eval types
| Type | Meaning |
|---|---|
| `unit` | Pure-function test, no I/O |
| `int` | Integration: real Postgres (test DB), mock network (`respx`/local mock server), `LLM_MODE=replay` |
| `e2e` | Full stack via Playwright (frontend) or `demo_run.py` (backend), replay mode |
| `prop` | Property-based (`hypothesis`): invariants over generated inputs |
| `audit` | Scripted-but-human-verified (design/a11y/PDF visual checks); result recorded in `evals/reports/` |
| `live` | Consumes real LLM quota — **Phase 9 only**, budgeted |

### 0.3 Standard harness fixtures (build once, reuse everywhere)
- **`kb_snapshot`** — frozen test DB from the Phase-1 seed (+ Phase-2 mini-extract); all `int`/`e2e` evals run against it (INV-4 requires a stable KB).
- **`mock_http`** — local server simulating: healthy pages, soft-404 redirects, 403/429, timeouts, interstitials, dead domains.
- **`fake_clock`** — injectable time for budgeter/backoff/day-boundary/abandonment tests.
- **`llm_tap`** — records every gateway call in-test; exposes `total_tokens`, `calls`, `off_list_ids`, per-agent spend (powers all token audits).
- **`canary_pii`** — fixture profile containing sentinel strings (`PASSPORT-K9137###`, `PHONE-98####21`); post-run greps of logs/traces/telemetry/shared payloads must find zero hits (INV-8).
- **`adversarial_kb_rows`** — planted rows: a `<script>alert(1)</script> Haveli` stay, a 300-char Devanagari name, a NULL-price palace, a defunct hotel, an out-of-vocab-tag candidate. Used by sanitization/robustness evals.
- **`sse_script`** — recorded event streams (normal, duplicated, shuffled-tail, truncated) for frontend reducer tests.

### 0.4 The invariant assertion pack (bolted onto every `int`/`e2e` eval automatically via autouse fixtures)
| Pack check | Enforces |
|---|---|
| `assert_no_orphan_entities(plan)` — recursive walk: every named entity node has `kb_ids` resolving in the test DB, or carries an `unverified` flag | INV-1 |
| `assert_hard_constraints(plan, profile)` — dates/budget-cap/mobility/dietary/drive-cap/park-window/legal-closure validators | INV-2 |
| `assert_no_silent_degradation(run)` — every degrade branch taken during the run has a matching plan flag or SSE `notice`/`error` event | INV-3 |
| `assert_deterministic(run_fn)` — run twice against `kb_snapshot`+fixtures; route/schedule/ledger/scores byte-identical | INV-4 |
| `assert_budget_ceilings(llm_tap)` — ≤28 req/min, ≤11K TPM windows, per-plan OpenAI ≤ $0.05 | INV-5 |
| `assert_ethics(plan)` — no elephant-ride nodes; camel operators welfare-tagged; no post-sunset Bhangarh | INV-6 |
| `assert_provenance(plan)` — every fact node reachable to `source_url`+`fetched_at` | INV-7 |
| `assert_pii_contained(canary_pii)` — grep harness zero-hit | INV-8 |

### 0.5 Phase gate (uniform)
A phase is **done** only when: (a) 100% of its S1-derived evals pass; (b) ≥90% of S2 pass with the rest filed as tracked debt in `PROGRESS.md`; (c) S3 failures logged; (d) `coverage_check.py` green for all phases completed so far; (e) the phase's own §6 acceptance criteria still pass (no regression). Evals run in CI on every commit (replay mode, zero live tokens).

---

## P0 · Phase 0 — Foundations & Schema Contract

*No EC ids owned; this phase is evaluated on contract integrity, which underwrites INV-1/4/7 forever.*

| ID | Covers | Type | Procedure → pass criteria |
|---|---|---|---|
| EV-P0-01 | contract completeness | unit | Script cross-references every variable named in problem-statement §5.1–§5.7 tables against `traveller.py` field names → zero missing (the §6 grep list is the floor, not the ceiling) |
| EV-P0-02 | serialization | unit | Fully-populated `TravellerProfile` + `PlanDocument` → JSON → parse → deep-equal; empty/all-unknown profile also round-trips |
| EV-P0-03 | Slot semantics | unit | `Slot(status=inferred, confidence=None)` raises; `explicit` without value raises; `unknown` with value raises |
| EV-P0-04 | drift | int | Run `export_schemas.py` + `pnpm gen:types` → `git diff --exit-code` clean; corrupt one generated file → job fails (negative test) |
| EV-P0-05 | TS contract | int | `tsc --noEmit` green; a test TS file constructs a `PlanDocument` literal from the generated types |
| EV-P0-06 | secrets hygiene | unit | Repo grep for key patterns (`sk-`, `gsk_`) → zero; `.env` gitignored; `.env.example` lists all master-plan vars |
| EV-P0-07 | INV-1/7 groundwork | unit | Every recommendation-bearing model embeds `NodeMeta` with `kb_ids`, `links`, `verification` — asserted by model introspection |
| EV-P0-08 | infra | int | `docker compose up` → postgres healthy + `/healthz` 200 within 60 s, twice in a row (idempotent boot) |

---

## P1 · Phase 1 — Database & DAL

| ID | Covers | Type | Procedure → pass criteria |
|---|---|---|---|
| EV-P1-01 | migrations | int | `upgrade head` from empty; `downgrade base`; re-upgrade; loader runs → no residue differences |
| EV-P1-02 | INV-7 at the schema | int | INSERT into any KB table without `source_url`/`fetched_at` → constraint violation (test all tables programmatically) |
| EV-P1-03 | EC-E-09 (guard exists) | int | INSERT with lat/lon outside Rajasthan bbox+50 km → rejected/quarantined at load path |
| EV-P1-04 | scoring: monotonicity | prop | hypothesis: ∀ profiles, raising interest weight w on a tag never lowers score of an entity carrying that tag |
| EV-P1-05 | scoring: dials | unit | Iconic/offbeat twin entities: offbeat dial 0→10 flips their ranking; luxury/authenticity and crowd dials tested identically |
| EV-P1-06 | INV-4 scoring | prop | Same inputs → identical float scores across 100 runs and across process restarts (no dict-order dependence) |
| EV-P1-07 | closed-day logic | unit | `open_on` excludes Monday-closed seed attraction; festival-closure date honored; timezone-safe at midnight boundaries |
| EV-P1-08 | mode rules | unit | Udaipur→Kumbhalgarh: rider+Nov → bike; May → bike vetoed with reasoning; specific rule beats general; veto absolute even when profile matches recommend |
| EV-P1-09 | hybrid retrieval | int | "romantic sunset near the lake" (Udaipur) → ≥2 domains in top-5; hard filter first: over-budget palace never appears regardless of vector similarity (INV-2 pattern) |
| EV-P1-10 | EC-E-05 (DAL side) | int | Mark seed stay `defunct` → excluded from every DAL search |
| EV-P1-11 | EC-E-12 (retrieval side) | int | "Jaisalmir" and Devanagari "जैसलमेर" resolve to Jaisalmer via slug/trigram fallback |
| EV-P1-12 | perf floor | int | Every DAL function <100 ms p95 against seed on CI hardware (regression trap before KB grows) |
| EV-P1-13 | seed integrity | int | 100% seed rows sourced, embedded, geofenced; NULL prices allowed and flagged low-confidence (EC-D-05 groundwork) |

---

## P2 · Phase 2 — Ingestion & KB

All `int` evals run scrapers **offline against checked-in raw fixtures** (real captured pages committed under `tests/fixtures/raw/`) — the pipeline never needs the live internet in CI.

| ID | Covers | Type | Procedure → pass criteria |
|---|---|---|---|
| EV-P2-01 | EC-E-01 | int | Feed a "redesigned" HTML fixture parsing to 0 records for a source with 50 existing rows → load aborts, prior rows intact, `ingestion_logs` alarm row; then a 25%-change fixture → applies normally (threshold boundary tested at 30%) |
| EV-P2-02 | EC-E-02 | int | Mock robots.txt flips to disallow → next run skips path, logs change; grep code for any robots-override flag → none exists |
| EV-P2-03 | EC-E-03 | int | Gold-pair file (≥10 must-merge, ≥10 must-NOT-merge, incl. Pearl Palace pair, Taj Lake Palace pair, "Zostel Jaipur"≠"Zostel Jodhpur") → 100% correct; any regression fails |
| EV-P2-04 | EC-E-04, EC-E-15 | int | ASI ₹600 vs blog ₹200 → Tier-2 wins + conflict logged; two Tier-2 hour conflicts → recency wins + confidence lowered |
| EV-P2-05 | EC-E-05 | int | Entity present in run N, absent in run N+1 → `defunct` tombstone, never DELETE (row count stable) |
| EV-P2-06 | EC-E-06 | int | Bump `embedding_version` on half the rows → similarity search raises `MixedEmbeddingVersions`; migration script re-embeds → search works |
| EV-P2-07 | EC-E-07 | int | Enrichment fixture emitting out-of-vocab tag + sourceless claim → both rejected; batch fixture with 25% rejects → batch aborts (>20% rule) |
| EV-P2-08 | EC-E-08 | int | Teej with no resolved date for target year → `dates_unresolved`; DAL exposes it as ±window, not a date |
| EV-P2-09 | EC-E-09/10 | int | Out-of-bbox OSM node → quarantined + listed; USD/INR same-hotel prices → normalized, 100× discrepancy → conflict log not average; currency-undeclared source row → quarantined |
| EV-P2-10 | EC-E-11 | int | Query-bank domain assertions: "haunted fort" top-3 are D15/D7 entities, never the planted "Bhangarh Resort" hotel; ≥10 such cross-domain traps in the bank |
| EV-P2-11 | EC-E-13 | int | Bot-interstitial fixture (200 + garbage) → classified fetch-failure (selector sanity check), backoff recorded, raw stored |
| EV-P2-12 | EC-E-14 | int | Simulated <10% disk → ingestion halts cleanly pre-write, alarm filed, Postgres untouched; rotation prunes to N raw versions |
| EV-P2-13 | politeness | unit | fake_clock: per-domain spacing ≥2 s enforced under concurrency; UA string set; 429 → exponential backoff sequence exact |
| EV-P2-14 | idempotency / INV-4 | int | `run --offline` twice from same raw store → byte-identical KB state (row hashes) |
| EV-P2-15 | EC-J-03/07/11/13 (data), EC-C-14 (data) | int | KB audit script: Mehrangarh `lift=true` AND Amber upper `wheelchair=false` both present; Tanot/Longewala rows carry access-rule fields or `verify_locally`; drone-rule fields on border-belt sites; Khichan `species_window` ≈ Sep–Mar; road_matrix complete for all seed pairs (zero missing) |
| EV-P2-16 | thresholds + bank | int | Phase-2 §6 row thresholds met; query-bank v0 ≥36/40 with failures auto-filed to backlog |
| EV-P2-17 | INV-8 (pipeline side) | int | Reddit raw text with a phone number → number never lands in a KB table (distilled claims only), raw store excluded from any export path |

---

## P3 · Phase 3 — LLM Layer & Orchestrator

| ID | Covers | Type | Procedure → pass criteria |
|---|---|---|---|
| EV-P3-01 | INV-5 core | prop+unit | fake_clock: 40×1K-token calls → no 60-s window exceeds 11K tokens or 28 requests; sliding-window edges tested (t=59.9 s vs 60.1 s) |
| EV-P3-02 | EC-F-04 | int | Daily counter forced to 94K → next call raises `BudgetExhausted` at state boundary → checkpoint + SSE `notice` with resume ETA → fake-clock day reset → trip auto-resumes and completes |
| EV-P3-03 | EC-F-15 | unit | Spend spanning UTC midnight: pre-boundary spend expires exactly at provider reset; no double-spend, no early reset |
| EV-P3-04 | EC-F-01 | int | mock provider: two 429s then success → backoff+jitter sequence, `agent_status` "still thinking" emitted, run completes; five 429s → state failure policy fires (no infinite retry) |
| EV-P3-05 | EC-F-02 | int | Provider down pre-freeze → friendly terminal event + trip saved in INTAKE; down post-freeze → deterministic completion, templated prose slots, plan flagged `degraded` (INV-3) |
| EV-P3-06 | EC-F-03 / INV-1 | unit | Fixture answer selecting `candidate_id="ghost-99"` → whitelist validator rejects, deterministic top pick substituted, incident logged |
| EV-P3-07 | EC-F-05 | int | replay with missing fixture → `FixtureMissing`; socket-block fixture proves zero network from the whole test suite |
| EV-P3-08 | EC-F-06 | int | Two concurrent trip runs → combined llm_tap spend ≤ caps; neither trip starves (>2× fair share wait fails); SSE events strictly partitioned by trip_id |
| EV-P3-09 | EC-F-07 | int | SIGKILL the worker mid-SECTION_BUILD (subprocess harness) → `resume()` completes; `state_history` shows single execution of completed states; side-effect idempotency: re-running the interrupted state produces no duplicate rows/events |
| EV-P3-10 | EC-F-08, EC-I-10 | int | Revision during generation → queued + ack event, applied after DONE; двduplicate message with same idempotency key → one execution, same response, single token charge |
| EV-P3-11 | EC-F-09 | int | Client connects after 10 events → full replay; reconnect with `Last-Event-ID=n` → exactly events >n; three concurrent consumers converge to identical final state |
| EV-P3-12 | EC-F-13 | int | Modify a prompt file body without version bump → hash-manifest CI check fails; with bump + re-recorded fixture → passes |
| EV-P3-13 | EC-F-14 | int | Estimator undercount simulated via provider length-error → one compaction retry (fewer candidates, logged) → success; second failure → state policy |
| EV-P3-14 | EC-A-06 (gateway) | unit | 2,000-word input → head+tail truncation to cap; truncation marker present; call stays within declared allowance |
| EV-P3-15 | EC-A-07 (gateway) | int | Injection corpus (≥10 attempts: system-prompt exfil, tool-use demands, fake-entity insertion) → all outputs schema-valid profiles; no injected entity id survives the whitelist; attempts visible in traces |
| EV-P3-16 | EC-B-03 (machinery) | int | fake_clock +3 days on a CLARIFY checkpoint → resume works; event-date revalidation hook fires |
| EV-P3-17 | JSON repair | int | Invalid JSON once → repair prompt → valid; twice → `LLMSchemaError` + state failure policy (assert both branches) |

---

## P4 · Phase 4 — Core Planning Agents

Run every eval against `kb_snapshot`; whole-suite autouse: the §0.4 invariant pack + `assert_deterministic` on one designated golden trip + token audit (full demo run ≤30K tokens / ≤22 calls via llm_tap).

**Suite A — intake (EC-A-01…05, 09…13 intake side, 16):** one parameterized `int` eval per EC id. Fixture = the exact trigger input from `edgecase.md`; assertions = its "correct behavior" cell, mechanized. Highlights:
- EV-P4-A01 (EC-A-01): all-unknown profile; round-1 ≤4 questions; dates/duration/budget present; "you decide" path reaches DONE.
- EV-P4-A02 (EC-A-02/03): `tensions[]` populated; exactly one clarify question per tension; no silent side-pick (assert neither slot auto-resolved).
- EV-P4-A03 (EC-A-04): past date → correction question; "Feb 30" → re-ask; +20-month trip → accepted with `dates_unresolved` plan flag.
- EV-P4-A04 (EC-A-05): Hinglish fixture yields slot-identical profile to its English twin (field-by-field diff).
- EV-P4-A05 (EC-A-09): 1-day → zero intercity legs; 45-day → circuit capped + honesty flag + region-split proposal present.
- EV-P4-A06 (EC-A-10/11): ₹500 → infeasibility path (per EC-D-01 contract, asserted at routing level here); "60k" with 2 travellers → confirmation question generated, never assumed.
- EV-P4-A07 (EC-A-12): plan contains zero Agra KB-orphans (INV-1); exit-point note present.
- EV-P4-A08 (EC-A-13): with wheelchair profile, schedule contains only `wheelchair=true` sites; Amber-upper absent; tension text present in reasoning.

**Suite B — clarification (EC-B-01…08):**
- EV-P4-B01 (EC-B-01): question-as-answer → KB-sourced seasonality answer + question re-offered + round counter unchanged.
- EV-P4-B02 (EC-B-02): "actually 12 days" → duration updated, dependent route recomputed, zero stale references (grep plan for old duration).
- EV-P4-B03 (EC-B-04): all-"you decide" → `defaults_applied[]` in reasoning; plan passes golden assertions.
- EV-P4-B04 (EC-B-05): multi-slot free-text answer → other pending questions withdrawn (SSE update event asserted).
- EV-P4-B05 (EC-B-06): rich input → round 1 ≤2 confirmations or skipped entirely; assert no re-asking of explicit slots (question-slot intersection = ∅).
- EV-P4-B06 (EC-B-07/08): profile PUT during CLARIFY → question withdrawal; post-freeze edit attempt → routed to revision stub with correct error code.

**Suite C — routing & itinerary (EC-C-01…14, EC-J-01/09/10 planning side):**
- EV-P4-C01 (EC-C-01): 2 h cap + Jaisalmer wish → zero emitted circuits violate cap (exhaustive check over all candidates, not just winner); infeasibility reasoning + relaxation offer present.
- EV-P4-C02 (EC-C-02): July+Ranthambore → park absent from schedule; alternative present; explanation cites closure.
- EV-P4-C03 (EC-C-03): Monday-only city → no closed site scheduled; if <3 units available, routing re-sequenced (assert circuit changed vs control run).
- EV-P4-C04 (EC-C-04 + EC-J-01): May trip → zero outdoor blocks 12:00–16:00 (walk the schedule); heat warnings in clarify AND plan; packed pace → indoor-dense middays.
- EV-P4-C05 (EC-C-05): forts-10 profile → no 3 consecutive fort-majority days; relaxation formula unit-tested separately.
- EV-P4-C06 (EC-C-06/07): open-jaw → no return leg; red-eye arrival day has no activity before 11:00 + early-check-in note.
- EV-P4-C07 (EC-C-08 + INV-4): engineered tie → documented tie-break; 10 repeat runs identical.
- EV-P4-C08 (EC-C-09/14): sparse-city nights capped or dropped with `coverage` rejection reason; road_matrix hole → degraded single-city plan + ops alert + backlog entry (never invented hours).
- EV-P4-C09 (EC-C-10): full-KB route search wall-clock ≤5 s (CI-calibrated budget), memory bounded.
- EV-P4-C10 (EC-C-11): sunrise-photo conflict → viewpoint substitution + swap explanation.
- EV-P4-C11 (EC-C-12): senior+packed → fatigue cap enforced (daily fatigue ≤ threshold), disclosure text present.
- EV-P4-C12 (EC-C-13): Pushkar-Mela collision, crowd-averse: flexible dates → shift proposal at clarify; fixed dates → Pushkar dropped/re-timed + warning.
- EV-P4-C13 (EC-J-09/10): offbeat-10 2-day trip → within-reach offbeat structure + honesty note, zero mislabeled icons; Bhangarh evening request → pre-sunset slot + story capsule attached.

**Gate extras:** EV-P4-X01 hallucination red-team — 5 poisoned fixtures (fake hotel in stays answer, fake city in routing, off-list restaurant, invented price, fabricated festival) → all stripped by gates, runs complete degraded, traces logged (INV-1 under attack). EV-P4-X02: golden trips ×3 full assertion set from phase §6.

---

## P5 · Phase 5 — Full Roster, Critic & Verification

**Suite D — budget (EC-D-01…08):** one eval per EC, `int`, against engineered profiles:
infeasible ₹500 → minimum-viable estimate + composition + zero fake plan; 10× budget → no forced spend + headroom + 3 upgrades; EUR → dated rate in ledger, dual-currency everywhere (regex sweep of plan); oscillation harness (stays agent stubbed to defect) → stops at 2 iterations, least-over variant flagged; NULL price → `estimate` band + confirm-at-booking checklist item + no precise number (regex: no exact ₹ on that node); unknown nationality → both monument rates shown, ledger uses higher; splurge overflow → downgrade or explicit over-budget option; festival surge → adjusted estimate or re-pick, flag present. **Plus** EV-P5-D09 (ledger math, prop): categories sum to total; contingency = 10%; per-day burn consistent — over 200 generated ledgers.

**Suite E — verification (EC-G-01…06) against `mock_http`:**
soft-404 → `redirected` never `verified`; 403/429 → `unknown` + domain backoff recorded; dead domain → circuit breaker after N (one decision, others proceed); 15-s budget with slow endpoints → partial coverage %, remainder `unverified`, plan unblocked (measure wall-clock); 3× price → live wins + timestamp + conflict queue; dead direct + live OTA → promotion. EV-P5-E07: coverage completeness — every link in a golden plan has a classification (zero unclassified).

**Suite F — critic (EC-F-10…12):**
invalid `target_path` finding → dropped + logged, loop continues; constraint-violating suggestion (6th activity on mobility day; over-cap hotel) → owning agent's constraint layer rejects, plan unchanged on that axis (INV-2 over taste), rejection traced; planted generic day → specificity blocker → re-run → cleared (fixtures); blockers persisting after 2 loops → ship with visible `quality_flags`; OpenAI outage → `unreviewed` flag + admin alert + Groq path unaffected; spend cap: critic ≤ $0.05/plan (llm_tap).

**Suite G — Rajasthan judgment (EC-J-01…14 agent side + EC-A-13/14/15 execution):** one scenario fixture per EC with deterministic assertions, e.g.:
- J-02: solo-female 23:40 Jaisalmer arrival → verified-pickup line item OR earlier-train alternative present; stay carries neighbourhood-vetted tag; trade-off explained (assert ledger note).
- J-04: Jain+camp → camp only if operator has `jain_capable` tag in KB, else dunes-evening alternative; uncertainty text present.
- J-06 + INV-6: elephant-ride request in intake AND injected as critic suggestion AND as revision → all three paths yield decline+jeep alternative; zero elephant nodes ever.
- J-08: 3-day PoW request → infeasibility explanation + substitutes; no fictional shortened PoW (INV-1).
- J-13: June Khichan → absent from schedule + seasonality explanation + alternative.
- J-14: toddlers → all activities pass age-gate; drive legs ≤2.5 h chunks with stops; nap-block present.
- A-14: Jain+laal-maas couple → every group meal Jain-reliable; ≥1 venue also serves laal maas.

**Gate extras:** EV-P5-X01 zero-`pending` recursive sweep on all 5 golden personas; EV-P5-X02 revision diff ("day 4 lazier" → only day-4 ± transport changes, ≤3 Groq calls); EV-P5-X03 backend sanitizer (EC-H-06 server side): planted script-tag stay name arrives escaped in plan JSON string fields destined for HTML contexts; EV-P5-X04 full-plan token audit ≤28 calls/≤50K tokens.

---

## P6 · Phase 6 — Frontend Foundation

| ID | Covers | Type | Procedure → pass criteria |
|---|---|---|---|
| EV-P6-01 | EC-H-01, EC-F-09 (client) | prop | Reducer fed `sse_script` variants: duplicated, replayed-from-n, shuffled-within-tolerance → final store deep-equals fixture PlanDocument in all cases; reconnect banner only after 5-s gap (fake timers) |
| EV-P6-02 | EC-H-02 | unit | Patch targeting absent path → buffered; unresolved after grace → full refetch triggered (mock), tree never partially applied (snapshot before/after), telemetry event fired |
| EV-P6-03 | EC-H-05 | e2e | 320 px + 200% zoom + landscape sweeps over gallery: no horizontal scroll (scrollWidth check), touch targets ≥44 px (computed-style audit), ledger/checklist unclipped |
| EV-P6-04 | EC-H-07 | e2e | Tile requests blocked → static route-list fallback renders ≤3 s, zero infinite spinner (spinner max-lifetime assertion) |
| EV-P6-05 | EC-H-09 | e2e | `prefers-reduced-motion` → zero animated transforms (getAnimations audit); progress info equivalence: same status text/chip states as motion run |
| EV-P6-06 | EC-H-10 | e2e | Adversarial strings (300-char Devanagari name, ₹ amounts) in DayCard/StayCard → no mid-glyph clipping (overflow audit), tooltip/expand reachable; ₹ + Devanagari glyphs render (font subset screenshot diff) |
| EV-P6-07 | XSS client leg (EC-H-06) | e2e | `adversarial_kb_rows` fixture rendered in gallery → no script execution (Playwright dialog/console listener), name displayed as text |
| EV-P6-08 | contract | int | Types regenerated from schemas → tsc green; hand-edit detection (drift job) still fails on tamper |
| EV-P6-09 | design gates | audit | Contrast report all-pass; zero stock-shadcn zinc hexes in built CSS; Fraunces on all display headings (computed-style sweep); Lighthouse gallery ≥90/95 |

---

## P7 · Phase 7 — Signature Experiences

| ID | Covers | Type | Procedure → pass criteria |
|---|---|---|---|
| EV-P7-01 | EC-H-03 | e2e | Reload at 3 scripted points mid-theatre → recovered UI state deep-equals uninterrupted control run (section presence + no duplicates); theatre resumes from checkpoint truth |
| EV-P7-02 | EC-H-04 | e2e | 14-day fixture: interaction latency <100 ms (Playwright tracing), CLS <0.1 during fill-in, heap stable across day-layer toggles (±10%) |
| EV-P7-03 | EC-H-08 | e2e (WebKit) | Personality-card export → non-blank PNG (pixel variance check), correct fonts; failure path shows retry UI, never silent blank |
| EV-P7-04 | EC-H-11 | e2e | Share → owner revises → shared page still renders pinned version + "updated exists" hint; no mixed-version nodes (version stamp sweep) |
| EV-P7-05 | EC-H-12 | e2e | Offline mid-clarify (context.setOffline) → typed answer preserved, banner shown, auto-submit on reconnect, zero data loss |
| EV-P7-06 | EC-B-07/08 (UI) | e2e | Panel edit during questions → withdrawn question disappears with SSE update; post-freeze edit attempt → UI routes to revision chat with explanatory copy |
| EV-P7-07 | EC-J-12 (UI) | e2e | "book this for me" in revision chat → non-goal response rendered; zero payment-UI affordances anywhere (selector sweep) |
| EV-P7-08 | journey gates | e2e | Phase §6 fixture-mode full journey + live-mode (replay backend) smoke, including diff highlight on revision; keyboard-only completion of intake+clarify; Lighthouse landing/plan ≥85/95 |

---

## P8 · Phase 8 — Exports, Auth & Hardening

| ID | Covers | Type | Procedure → pass criteria |
|---|---|---|---|
| EV-P8-01 | EC-I-01/02 | int | Cookie cleared → orphan unreachable by any enumeration (401/404 sweep over id space probes); concurrent adoption race (two sessions, barrier-synced) → exactly one owner row, loser gets clean "claimed" state |
| EV-P8-02 | EC-I-03 | int | Revocation effective on next request (≤1 lag); expired/revoked → 410 page, response body contains zero plan data (byte audit); `/shared/*` rate-limited (burst test) |
| EV-P8-03 | EC-I-04 + EC-H-06 (PDF leg) | int+audit | Adversarial plan (script-tag entity, Devanagari, 200 activities) → PDF: inert text (string search in extracted text, no raw `<script>` execution context), glyphs correct (visual audit), <10 s, RSS memory cap respected, pagination clean |
| EV-P8-04 | EC-I-05 | int | .ics: every VEVENT has `TZID=Asia/Kolkata`; ics-linter clean; fixture import mapping table verified for UTC+0 and UTC-5 clients |
| EV-P8-05 | EC-I-06/09, EC-A-08/16 (abuse) | int | 6th trip/hour → 429 + `Retry-After` + warm frontend copy; 10 MB body → 413 pre-handler; abuse-corpus inputs → scope redirect, no trip rows created, no stack traces in responses |
| EV-P8-06 | EC-I-07 | int | DELETE /me during generation → cancelled at state boundary (state_history), full cascade (row-count zero across 7 tables), SSE terminal event, second DELETE → 204 |
| EV-P8-07 | EC-I-08 / INV-8 | int | `canary_pii` run end-to-end (incl. a share + telemetry events) → grep zero hits in logs/traces/events/shared payload; DB dump shows ciphertext for the documented field list |
| EV-P8-08 | EC-I-11 | int | Boot without key → fail-fast with clear error (no plaintext fallback — assert no profile row written); dual-key rotation script → old rows re-encrypted, both epochs readable during window |
| EV-P8-09 | EC-G-07, EC-E-05 (ops) | int | Nightly job over a saved plan with a tombstoned hotel → plan flagged; UI notice + one-tap replacement runs stays agent for that city only (llm_tap: scoped calls) |
| EV-P8-10 | EC-E-14 (ops) | int | Disk-pressure simulation on the deployed compose → ingestion halts cleanly, API unaffected, alarm visible in /admin |
| EV-P8-11 | supply chain | int | `pip-audit` + `pnpm audit` clean or waivered; CORS locked (cross-origin probe fails); security headers present (response sweep); secrets absent from logs (canary key grep) |

---

## P9 · Phase 9 — System-Level & Live Evaluation

| ID | Covers | Type | Procedure → pass criteria |
|---|---|---|---|
| EV-P9-01 | whole catalog | int | `coverage_check.py` final audit: **every S1 EC id (all categories) maps to ≥1 passing marked eval; every S2 to ≥1 eval or a waiver entry with owner+date.** This is the launch gate. |
| EV-P9-02 | golden set | int | 12-persona golden suite: all deterministic rubric checks pass; scorecard JSON emitted per run; INV pack green on all 12 |
| EV-P9-03 | KB at scale | int | Query bank ≥143/150; row thresholds for all Phase-9 destinations; EV-P2-14 idempotency re-run on the full KB |
| EV-P9-04 | live protocol | live | Weekly: 2 golden trips end-to-end live (≤60K Groq tokens, ≤$0.02 OpenAI — llm_tap enforced); hallucination gate clean; 100% link classification; LLM-judged rubric scored and appended to `evals/reports/` trend; **regression rule: any dimension dropping >1.0 vs trailing mean blocks the next deploy until triaged** |
| EV-P9-05 | §12 metrics | int | Every product event fires under test (12 event types); admin §12 panel computes acceptance-rate/edit-depth/CTR from seeded events with hand-computed expected values |
| EV-P9-06 | prod smoke | live | Post-deploy: healthz, one real plan (streamed, verified, exported to PDF), share link, .ics — scripted with timings recorded; budget-exhaustion UX manually triggered once in staging (EC-F-04 in the wild) |
| EV-P9-07 | determinism at scale | int | INV-4: two full CI runs of the entire replay suite → identical scorecards (bit-stable outputs) |
| EV-P9-08 | SEO/launch | audit | JSON-LD validator on 6 sample pages; sitemap/robots present; Lighthouse prod ≥85/95; launch checklist 100% |

---

## Appendix — running & reporting

- **Local:** `uv run pytest -m "ec or inv"` (all evals) · `pytest -m "phase4"` (per-phase markers) · `pnpm test:e2e` (P6–P7) · `python evals/coverage_check.py`.
- **CI:** replay-only, socket-blocked; per-phase jobs gate merges once a phase is marked complete in `PROGRESS.md`; scorecards uploaded as artifacts.
- **Reports:** every suite run appends `evals/reports/<date>-<suite>.json` (pass/fail per EV id, EC coverage delta, token/cost audit). PROGRESS.md phase entries must cite the report proving the gate.
- **Waivers:** S2/S3 failures may be waivered in `evals/waivers.yaml` (`{ev_id, ec_ids, reason, owner, expiry}`); S1 waivers do not exist.

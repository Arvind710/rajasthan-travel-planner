# Eval harness (`backend/evals/`)

The runnable implementation of `Docs/evals.md` (the spec) and `Docs/edgecase.md`
(the EC/INV oracle). Read those two first — this file only covers how the
harness in this directory works and the regression policy Phase 9 requires
(`phase-9-evaluation-and-launch.md` §4.1) be written down somewhere durable.

## Layout

| Path | What |
|---|---|
| `golden_trips/personas.py` | The 12 golden `TravellerProfile`s (`GOLDEN_PERSONAS`). Phase 4 shipped 5; Phase 9 added 7 more to cover every problem-statement §4 archetype plus edge-case-load-bearing profiles (repeat-visitor offbeat-weighting, toddlers age-gate, wheelchair, Jain+laal-maas, senior+packed pace). |
| `golden_trips/kb_fixture.py` | The one deterministic synthetic KB every golden-trip test/script seeds (`seed_golden_kb`). Additive-only by convention — see the module docstring before touching it. |
| `rubric.py` | EV-P9-02: runs all 12 golden personas end-to-end (replay mode) and scores each against 7 deterministic dimensions (0.0–1.0), writing `reports/<date>-p9-golden-rubric.json`. Pass/fail gating itself lives in `tests/test_p4_golden_trips.py` / `test_p5_golden_trips_extended.py` / `test_p9_golden_trips_12.py` — this script is the trend-tracking artifact, not a second gate. |
| `run_query_bank.py` / `query_bank.yaml` | EV-P2-16 / EV-P9-03: the query bank (150+ queries across all 16 KB domains as of Phase 9), hybrid-retrieval assertions per query. |
| `coverage_check.py` | EV-P9-01: parses `edgecase.md` + `evals.md`, collects `@pytest.mark.ec`/`@pytest.mark.inv` markers from the test tree, fails if any S1 id owned by a completed phase lacks a passing eval. The launch gate. |
| `waivers.yaml` | S2/S3 waivers (`{ev_id, ec_ids, reason, owner, expiry}`). S1 ids may never be waived. |
| `reports/` | Every suite run's `<date>-<suite>.json` scorecard (git-committed, per evals.md's Appendix — "every suite run appends... PROGRESS.md phase entries must cite the report proving the gate"). |
| `live_eval.py` | EV-P9-04: the budgeted weekly live-LLM run (2 golden trips, real Groq/OpenAI). The ONLY sanctioned live-LLM consumer besides prod smoke — everything else in this directory is replay-mode, zero network. |

## Running

```bash
# From backend/, with the test DB migrated and these env vars set
# (see tests/conftest.py's os.environ.setdefault block for the exact
# non-secret dev values):
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/travel_planner_test
PII_ENCRYPTION_KEY=...
SUPABASE_JWT_SECRET=...
LLM_MODE=replay

.venv/bin/pytest tests/ -q                          # everything, replay, zero network
.venv/bin/pytest -m "ec or inv"                      # only EC/INV-marked evals
.venv/bin/pytest -m phase9                           # only this phase's own new tests
.venv/bin/python3 -m evals.rubric                    # scorecard -> evals/reports/
.venv/bin/python3 -m evals.run_query_bank            # query bank pass rate
.venv/bin/python3 evals/coverage_check.py            # the launch gate
```

## Regression policy (Phase 9 §4.1)

**Any prompt-version bump or scoring-formula change requires rerunning
affected evals in replay mode, and recording the score delta in the PR
description** — not just "tests still pass," but what moved and why, since a
formula change can flip which candidate wins a tie without failing a single
existing assertion if nothing pins the exact winner.

Concretely, before merging a change that touches any of:

- a prompt body under `app/prompts/**/*.vN.md` (whether or not the version
  number changed — see below for why the CI check catches the "forgot to
  bump" case),
- `app/dal/scoring.py` (`taste_score`, `hybrid_rank`, the dial formulas),
- any ranking/selection logic in `app/agents/{routing,itinerary,stays,
  transport,food,experiences,budget}.py`,
- KB fixture rows in `evals/golden_trips/kb_fixture.py` (even additive rows —
  aggregates like `annotate_schedulable_units` and anything payload-feeding
  shift),

you must:

1. Re-record golden-trip LLM fixtures with the two-pass cycle (see
   `scripts/capture_golden_payloads.py`'s own docstring for why two passes —
   compose/critic payloads embed other agents' real narrated output):
   ```bash
   python scripts/capture_golden_payloads.py && python scripts/author_golden_fixtures.py
   python scripts/capture_golden_payloads.py route_search,itinerary,stays,transport,food,budget && python scripts/author_golden_fixtures.py
   ```
2. Run the full golden-trip suite (`pytest tests/test_p4_golden_trips.py
   tests/test_p5_golden_trips_extended.py tests/test_p9_golden_trips_12.py`)
   and the full backend suite — a fixture regeneration that silently changes
   OTHER personas' schedules (not just the one you meant to affect) is a real
   failure mode, not a false alarm; see PROGRESS.md's Phase 9 entry for a
   concrete incident (adding competitive attractions to Jaipur for one new
   persona starved the Experiences Agent's free-slot-dependent ethics/royal-
   experience insertion for several others).
3. Re-run `python3 -m evals.rubric` and diff the new `reports/<date>-*.json`
   against the previous one; paste the delta (which dimension, which
   persona, old score → new score) into the PR description. A dimension that
   drops is not automatically wrong — but it must be explained, not silent.
4. If the change also affects query-bank ranking, re-run
   `evals.run_query_bank` and note the pass-rate delta too.

**Enforcement that already exists, not duplicated here:**
`scripts/check_prompt_manifest.py` (CI, EC-F-13) hashes every prompt body
against `app/prompts/manifest.json` and fails if a body changed without a
version bump — since fixture keys are `(prompt_id, version, payload_hash,
tier)`, an unbumped body edit would otherwise make replay silently honor a
fixture recorded against different wording. This transitively forces step 1
above: bump the version (required to pass CI) → the fixture key changes →
replay raises `FixtureMissing` until you re-record. There is no separate
"did you touch a fixture" checker beyond this — the missing-fixture failure
itself is the enforcement.

## Waivers

S2/S3 eval failures may be waived in `waivers.yaml` with an owner and an
expiry date; S1 waivers do not exist (`coverage_check.py` enforces this — an
S1 id in `waivers.yaml` is treated as still failing). Waivers are for
genuine, tracked gaps ("this mechanism isn't built yet"), never a way to
silence a flaky or newly-broken test — see the root CLAUDE.md's rule #5
("Green tests ≠ done") before reaching for one.

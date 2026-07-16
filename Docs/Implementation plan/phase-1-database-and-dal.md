# Phase 1 — Database, KB Schema & the Data Access Layer

> You are Gemini 3.1 Pro (high) in Antigravity, implementing Phase 1 of 9. Read this file, then `PROGRESS.md`, then `Docs/architecture.md` §3.1, §3.4, §3.5 and problem-statement §9. Definition of done = every box in §6.

## 1 · Context capsule

Multi-agent Rajasthan travel planner. Facts live in a **Rajasthan Knowledge Base** (Postgres + pgvector) organized as sixteen knowledge domains (`architecture.md` §3.1, D1–D16); agents *query* it through a typed **Data Access Layer** — they never write SQL and never ask an LLM for facts. Retrieval is hybrid: hard SQL filters first (constraints prune, never rank — problem statement §9.1), then vector similarity + weighted taste-tag scoring on survivors. All scoring is deterministic Python.

## 2 · Starting state

Phase 0 shipped: repo scaffold, Docker Compose with pgvector Postgres, Pydantic contract models (`app/models/{traveller,plan,kb}.py`), CI. No tables, no DAL, no data.

## 3 · Objective & scope

**In:** full relational schema + Alembic migrations for KB and app tables; SQLAlchemy models; local embedding service; DAL with hybrid retrieval and deterministic taste scoring; a small hand-curated seed fixture (real, sourced data) so everything is testable before scrapers exist.
**Out:** scrapers/ingestion (Phase 2), any LLM usage (Phase 3+), API endpoints beyond healthz.

## 4 · Tasks

### 4.1 Migrations & tables (Alembic, single initial revision + follow-ups as needed)
Enable `vector` extension. Create, per `architecture.md` §3.4:

- **KB tables (one per domain concept):** `regions`, `cities`, `attractions` (with typed sub-catalogue discriminator: `kind ∈ {fort, palace, stepwell, cenotaph, temple, haveli, museum, night_experience, other}` + kind-specific JSONB), `stays` (tier enum from D11: hostel→ultra→camp→eco→quirky), `royal_experiences`, `restaurants`, `dishes`, `experiences` (with `ethics_tags[]`, `booking_window_days`), `wildlife_parks` + `park_zones`, `transport_legs`, `road_matrix` (city_pair PK, road_hours, road_quality, scenic_rating), `scenic_routes` (+ ordered stops JSONB), `mode_rules` (see 4.4), `rentals`, `events` (fixed vs lunar date fields + per-year resolution table `event_dates`), `stories` (kind ∈ {history, legend, folklore, film}; polymorphic `entity_ref`; `tell_when` hook text), `culture_elements`, `viewpoints` (subject, best_time, best_months, drone_allowed), `markets`, `film_locations`, `offbeat_sites` (access_rules, permit_required), `climate_monthly`, `practical_intel`, `scam_patterns`.
- **Shared envelope columns on every KB table:** `id (uuid)`, `name`, `slug`, `lat/lon`, `city_id FK nullable`, `region_id FK nullable`, `description`, `media JSONB`, `source_url NOT NULL`, `source_tier smallint`, `fetched_at NOT NULL`, `confidence real`, `verified_at`, `embedding vector(384)`, `search_text` (generated, for trgm fallback).
- **`taste_tags`**: `(entity_table, entity_id, tag, weight real)` with an enum-checked tag vocabulary table `tag_vocab` (seed ~60 tags: `romantic, offbeat, iconic, royal, photogenic, crowded-early, jain-reliable, kid-friendly, senior-easy, adventure, spiritual, artisan, sunset, sunrise, haunted, film-location, …`).
- **App tables:** `trips`, `traveller_profiles` (profile JSONB + schema_version), `plans` (trip_id, version, document JSONB, blackboard JSONB checkpoint), `agent_traces`, `llm_calls`, `verification_results`, `ingestion_logs`.
- Indexes: ivfflat on embeddings (lists=100), GIN on taste_tags(tag), btree on (city_id), composite on road_matrix pair.

### 4.2 SQLAlchemy models + repositories
`app/db/models.py` mirroring the above; `app/db/session.py` (async engine). Keep Pydantic KB read-models in `app/models/kb.py` separate from ORM (DAL returns Pydantic, never ORM objects).

### 4.3 Embedding service
`app/dal/embeddings.py`: sentence-transformers `BAAI/bge-small-en-v1.5` (384-dim), lazy-loaded singleton, `embed_batch(texts) -> list[list[float]]`. Script `scripts/embed_pending.py` embeds rows where `embedding IS NULL`. Add `sentence-transformers` to deps (CPU is fine).

### 4.4 Deterministic scoring & mode rules
`app/dal/scoring.py` — pure functions, heavily unit-tested:
```python
def taste_score(entity_tags: dict[str, float], taste_vector: dict[str, float],
                dials: Dials) -> float
# base = normalized weighted dot-product of tag weights × interest weights
# dial adjustments (each dial 0–10): iconic↔offbeat shifts weight between 'iconic'/'offbeat' tags;
# luxury↔authenticity between 'polished'/'immersive'; crowd_tolerance penalizes 'crowded-*' tags
# document the exact formula in the docstring; must be reproducible & explainable
def hybrid_rank(candidates, query_embedding, taste_vector, dials,
                w_vec=0.4, w_taste=0.45, w_quality=0.15) -> list[Scored]
```
`mode_rules` table rows are declarative: `{leg_pattern | any, months[], profile_predicates JSONB (e.g. {"riders":true,"kids":false}), recommended_mode, veto_modes[], reasoning_text}`. `app/dal/transport.py: recommend_mode(leg, profile, month)` evaluates them (specific-over-general precedence, vetoes absolute). Seed the six illustrative rules from `architecture.md` §3.1-D12's matrix.

### 4.5 The DAL (`app/dal/`)
Implement exactly the surface in `architecture.md` §3.5: `stays.search`, `attractions.open_on` (closed-day + festival-closure logic lives here), `routing.road_hours`, `taste.rank`, `retrieve.similar`, `transport.recommend_mode`, `stories.attached_to`, `discover.query` (cross-domain: fan out to per-domain searches, merge by normalized score). All functions: typed params, typed Pydantic returns, no raw SQL leakage upward, docstrings with an example call.

### 4.6 Seed fixture (real data, hand-curated)
`ingestion/seeds/seed_minimal.json` + loader `scripts/load_seed.py`. Cover **Jaipur + Udaipur** only, but across domains: ≥12 attractions (incl. Amber, City Palace ×2, Jantar Mantar, Hawa Mahal, Panna Meena ka Kund, Monsoon Palace, Bagore-ki-Haveli), ≥8 stays spanning tiers (incl. one palace, one heritage, one hostel), ≥8 restaurants (incl. LMB, an Ambrai-class lake view), ≥4 experiences, ≥3 viewpoints, ≥4 stories, ≥3 events (Teej, Gangaur, JLF), road_matrix rows for Jaipur↔Udaipur↔Pushkar↔Jodhpur, climate rows for both cities, the 6 mode rules. **Every row must carry a real `source_url`** (Wikipedia/official site is fine) and honest `confidence`; unknown prices = NULL, never guessed. Opening hours/prices must be plausible and sourced — this fixture is also the Phase-4 test bed.

## 5 · Deliverables
Migrations, ORM + read models, embeddings service, scoring module, DAL, seed fixture + loader, unit tests for scoring/DAL, PROGRESS.md entry.

## 6 · Acceptance criteria
- [ ] `alembic upgrade head` from empty DB succeeds; `downgrade base` also succeeds.
- [ ] `python scripts/load_seed.py && python scripts/embed_pending.py` → zero rows with NULL embedding; zero rows with NULL source_url (DB constraint proves it).
- [ ] Golden DAL query passes as a pytest: `dal.stays.search(city="udaipur", character=[Heritage, Palace], max_price_band=..., view=LakeView)` returns ≥1 seeded row with link + provenance.
- [ ] `dal.attractions.open_on("jaipur", <a Monday>)` excludes any seeded attraction closed Mondays.
- [ ] `recommend_mode(udaipur→kumbhalgarh, rider_profile, month=11)` → bike recommended; same leg `month=5` → bike vetoed (tests the two seeded rules).
- [ ] `taste_score` unit tests: monotonicity (raising an interest weight never lowers a matching entity's score), dial behaviour (offbeat dial ↑ ⇒ offbeat-tagged entity outranks iconic twin), determinism (same input → same output).
- [ ] `dal.discover.query("romantic sunset near the lake", city="udaipur")` returns a mixed-domain result set (≥2 domains represented) from seed data.
- [ ] `pytest`, `ruff`, `mypy` green; CI green.

## 7 · Guardrails & anti-goals
No scraping, no HTTP calls to the internet (seed is hand-written), no LLM usage. Don't add Redis/Celery. Don't return ORM objects from the DAL. Don't let closed-day logic leak anywhere except `attractions.open_on`. Embedding model download is allowed (one-time, cached).

## 8 · Phase evaluation
Run `Docs/evals.md` §P1 (EV-P1-01…13). Gate status as of 2026-07-16: green — `coverage_check.py` clean for this phase's EC ids (EC-E-09, EC-E-05, EC-E-12). See `PROGRESS.md`'s "Phase 0-2 Evals" entry.

## 9 · On completion
PROGRESS.md entry, conventional commits, repo green.

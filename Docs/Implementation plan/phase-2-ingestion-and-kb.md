# Phase 2 — Ingestion Pipeline & Knowledge-Base Build

> You are Gemini 3.1 Pro (high) in Antigravity, implementing Phase 2 of 9. Read this file, then `PROGRESS.md`, then `Docs/architecture.md` §3.1–§3.3, §3.6. Definition of done = every box in §6.

## 1 · Context capsule

The planner's promise — verified, linked, current, taste-aware — rests on a **Rajasthan KB built offline from the public internet**. This phase builds the ingestion machine: polite scrapers/API clients → raw-first storage → normalization → entity resolution → the Postgres KB (Phase 1 schema), plus offline LLM enrichment for taste tags and story capsules. The data plane has no latency constraints: slow, polite, thorough. Legality rules (`architecture.md` §3.6) are hard requirements: robots.txt respected, no auth/CAPTCHA/paywall bypass, low volume, verbatim review text never republished.

## 2 · Starting state

Phases 0–1 shipped: contracts, full KB schema, DAL, embeddings, seed for Jaipur+Udaipur. No scrapers. `ingestion/` contains only `seeds/`.

## 3 · Objective & scope

**In:** the `Source` framework; Tier-1 sources (all), key Tier-2 sources, minimal Tier-3; entity resolution; offline Groq enrichment with strict quota discipline; APScheduler job registry; KB coverage for **8 seed destinations**: Jaipur (+Amber), Udaipur, Jodhpur, Jaisalmer (+Sam/Khuri/Kuldhara), Pushkar, Bundi, Ranthambore, Mandawa/Nawalgarh (Shekhawati). Query-bank v0 (40 queries) passing.
**Out:** plan-time verification (Phase 5), nightly production schedules (Phase 8 wires them), full 150-query bank (Phase 9), Instagram (explicitly deferred — manual/curated only).

## 4 · Tasks

### 4.1 Framework (`ingestion/core/`)
```python
class Source(Protocol):
    name: str; tier: int; domains: list[str]        # which D1–D16 it feeds
    def discover(self) -> Iterable[FetchTask]       # URLs / API calls to make
    async def fetch(self, task) -> RawRecord        # via shared polite client
    def parse(self, raw) -> list[NormalizedRecord]  # pure, re-runnable offline
```
- **Polite client:** shared `httpx.AsyncClient` wrapper — robots.txt cache (`urllib.robotparser`), per-domain token bucket (1 req / 2–5 s), identifying UA (`RajasthanPlannerBot/0.1 (+contact email)`), exponential backoff on 429/5xx, hard per-run page caps.
- **Raw store:** `data/raw/{source}/{YYYY-MM-DD}/{sha1(url)}.json.gz` — verbatim body + headers + fetched_at, written **before** parsing. Parsers must run from raw store without network (`--offline` flag).
- **Loader:** normalized records → upsert into KB tables keyed by resolution (4.3); write `ingestion_logs` row per run (records added/updated, failures, duration).
- CLI: `python -m ingestion run <source> [--offline] [--limit N]` and `python -m ingestion status`.

### 4.2 Sources to implement (priority order)
**P0 — Tier 1 (APIs/dumps, build all):**
| Source module | Feeds | Notes |
|---|---|---|
| `wikivoyage` | D1 cities/regions, practical | API; CC-licensed prose → city cards |
| `wikipedia_wikidata` | D2, D7 attraction facts, coords, images | SPARQL for monuments-in-Rajasthan + page extracts |
| `osm_overpass` | POI existence/coords for stays/restaurants/viewpoints | bounded queries per city |
| `osrm_matrix` | `road_matrix` for all seed-city pairs + key satellites | public OSRM or docker; cache forever |
| `open_meteo` | `climate_monthly` per city | archive API, monthly normals |
| `astral_sun` | sunrise/sunset (computed, no network) | library, not scraper |
| `reddit` | scam patterns, road conditions, hidden gems, solo-female notes | public `.json` endpoints; store thread text in raw only; distilled claims into KB (4.4) |
| `archive_gutenberg` | D2/D3 story capsules substrate (Tod's *Annals*, gazetteers) | download once; chunk to raw store for enrichment |
| `ebird` | D10 hotspots + seasonality (Keoladeo optional now, Ranthambore area) | free key |
| `unesco` | D4/D7 listings | small static fetch |

**P1 — Tier 2 (polite scrape, ground truth):** `rtdc` (attraction lists, festival calendar), `asi_tickets` (prices Indian/foreigner, closed days), `fmdss_forest` (Ranthambore zones, booking windows, seasonal closures — parse rules into `wildlife_parks`/`park_zones`), `erail` (train legs for the seed city-pairs incl. Jodhpur–Jaisalmer overnight, Jaipur–Delhi), `ihha` (heritage-stay directory → D11 tiers), `mehrangarh_trust` + `drik_panchang` (event dates resolution for current + next year).

**P2 — Tier 3 (minimal, careful):** `google_places` (**API, not scraping**: ratings, review counts, hours, price level for stays/restaurants of the 8 destinations; stay within free credit — batch + cache), `booking_bands` (Playwright, behind `ENABLE_OTA_SCRAPE=false` default flag: price *bands* + URLs for ~top-20 stays/city, one polite pass).

### 4.3 Entity resolution (`ingestion/normalize/resolve.py`)
Candidate match = same city AND (geohash-6 proximity OR trigram name similarity ≥ 0.6 via rapidfuzz after normalization: lowercase, strip "hotel/the/palace" stopwords cautiously). Merge policy: field-level, higher tier wins, ties → newer `fetched_at`; keep all source attributions in `media/provenance` JSONB; log conflicts to `ingestion_logs.details`. Unit-test with tricky real cases ("Taj Lake Palace" vs "Lake Palace Udaipur"; "Mehrangarh" vs "Mehrangarh Fort Museum").

### 4.4 Offline LLM enrichment (`ingestion/enrich/`)
Groq `llama-3.3-70b-versatile`, **offline batch with hard quota discipline**: global daily cap 60K tokens (configurable), resumable checkpoint file, runs over multiple days if needed; every call through the Phase-0-style fixture cache so re-runs are free (if Phase 3's LLM client doesn't exist yet, implement a thin local version in `ingestion/enrich/llm.py` and note it for Phase-3 consolidation).
Jobs: **(a) taste-tagger** — entity description + distilled review/blog text → `taste_tags` from the controlled `tag_vocab` only (JSON mode, reject out-of-vocab); **(b) story-capsule writer** — Tod/gazetteer/Sahapedia chunks → ≤200-word retold capsules with `entity_ref`, `tell_when`, `source_url` (attributed retelling, no verbatim copying); **(c) claim distiller** — Reddit/blog text → one-line intel notes (`scam_patterns`, practical notes) each pointing to its source thread.

### 4.5 Scheduling & query bank
- `ingestion/jobs.py`: APScheduler registry with cadences from `architecture.md` §3.3 (register, but only manual triggers need to work this phase).
- `evals/query_bank.yaml` **v0 — 40 queries** spanning all 16 domains (≥2 each). Include at minimum: "bike loop from Udaipur", "most haunted fort near Jaipur", "authentic Kalbeliya not a dinner show", "best sunset spot in Jaisalmer", "heritage stay under ₹8k Jodhpur", "Jain food safe restaurants Udaipur", "where was Octopussy filmed", "Ranthambore zone advice October", "royal high tea Jaipur", "stepwells near Jaipur", "solo female safe area to stay Jodhpur", "Pushkar fair dates crowd warning". Runner: `python -m evals.run_query_bank` → each query embedded → `dal.discover.query` → assert ≥3 sourced entities; emit a coverage report (pass/fail per query, per-domain counts).

## 5 · Deliverables
Framework + ≥16 source modules, resolver, enrichment jobs, seed-destination KB, query-bank v0 + runner, ingestion CLI, tests (parsers run offline from checked-in raw samples), PROGRESS.md entry.

## 6 · Acceptance criteria
- [ ] `python -m ingestion run <every P0/P1 source> --limit …` completes without unhandled errors; `ingestion_logs` rows written.
- [ ] Row thresholds (post-run, across the 8 destinations): cities ≥ 8, attractions ≥ 120, stays ≥ 150, restaurants ≥ 80, experiences ≥ 40, viewpoints ≥ 25, events ≥ 20 (with resolved dates for the coming 12 months), stories ≥ 40, road_matrix complete for all seed pairs, scam_patterns ≥ 10.
- [ ] 100 % of KB rows have `source_url` + `fetched_at`; ≥ 95 % embedded (run `embed_pending`).
- [ ] Entity resolution test suite green; a Booking-band + Google-Places + OSM record for the same hotel produces **one** stay row with merged provenance.
- [ ] Query-bank v0: ≥ 36/40 queries pass (≥3 entities each); failures documented in PROGRESS.md as backlog.
- [ ] Parser determinism: `run --offline` from raw store reproduces identical KB state (idempotent upserts).
- [ ] robots.txt honoured (unit test the polite client against a mock disallow); per-domain rate limiting verified in a test with a fake clock.
- [ ] Enrichment: taste-tagger rejects out-of-vocab tags (test with fixture); story capsules all carry `source_url`.

## 7 · Guardrails & anti-goals
Never bypass robots/CAPTCHA/auth; no headless scraping of Google (API only); OTA scraping stays behind the default-off flag and ≤ 1 req/3 s; no verbatim review text stored in KB tables (raw store only). Keep total Groq usage ≤ 60K tokens/day — if the budget is exhausted, checkpoint and stop cleanly. Don't refactor Phase-1 DAL beyond what loading requires. Instagram: skip.

## 8 · Phase evaluation
Run `Docs/evals.md` §P2 (EV-P2-01…17). Gate status as of 2026-07-16: green — `coverage_check.py` clean for this phase's EC-E-*/EC-J-*/EC-C-14 ids. See `PROGRESS.md`'s "Phase 0-2 Evals" entry.

## 9 · On completion
PROGRESS.md entry (include row counts + query-bank score), commits, repo green.

# Runbook

Phase 9 §4.5 deliverable. Written to be followable by an operator who has
never touched this codebase before, and peer-reviewed against a real deploy
performed while writing it (see PROGRESS.md's Phase 9 entry for the actual
environment stood up, timings, and trip id).

## 1 · Architecture recap (what you're deploying)

One modular monolith (`Docs/architecture.md` §4/§7), not microservices:

| Piece | What | Where it runs |
|---|---|---|
| **API** | FastAPI app (`backend/app/main.py`) — REST + SSE, serves `/api/v1/*`, `/admin`, `/healthz` | Railway or Fly.io |
| **Scheduler** | APScheduler, in-process inside the SAME API container (`ENABLE_SCHEDULER=true`) — nightly link-recheck, budget audit, clarify-abandonment metrics, KB refresh cadences | Same container as API |
| **Postgres** | pgvector-enabled Postgres — 35+ tables, the full KB + trips/plans/events | Neon or Supabase Postgres |
| **Frontend** | Next.js 15 (App Router) | Vercel |
| **Raw ingestion store** | `backend/data/raw/` — cached HTTP fetches ingestion replays from | A persistent volume (Railway/Fly volume, or R2/S3 if you outgrow local disk) |

There is no separate "worker" process today — `backend/docker-compose.yml`'s
`worker` service is a placeholder (`sleep 3600` loop) for a future queue if
one becomes necessary; it does nothing and does not need to be deployed.

## 2 · Environment variables

Full list lives in `.env.example` (repo root) — copy it to `backend/.env`
(and the `NEXT_PUBLIC_*` ones to `frontend/.env.local`) for local dev. In
production, set these directly in Railway/Fly/Vercel's dashboard/CLI —
never commit real secrets.

### Backend (Railway/Fly)

| Var | Required | Notes |
|---|---|---|
| `DATABASE_URL` | yes | `postgresql+asyncpg://...` — Neon/Supabase connection string, asyncpg driver prefix |
| `GROQ_API_KEY` | yes (for `LLM_MODE=live`) | Free tier: 100K tokens/day total across models |
| `OPENAI_API_KEY` | yes (for `LLM_MODE=live`) | Only the Taste Critic + eval judge use this; ≤$0.05/plan |
| `LLM_MODE` | yes | `live` in production. Never `replay` in prod — replay only serves recorded fixture responses |
| `PII_ENCRYPTION_KEY` | yes | Fernet key, `python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Boot fails fast without it (rule #9, CLAUDE.md) — by design, no plaintext fallback |
| `PII_ENCRYPTION_KEY_PREVIOUS` | only during rotation | See §7 |
| `SUPABASE_JWT_SECRET` | yes | From Supabase project settings → API → JWT Secret (legacy HS256 secret, not the anon/service key) |
| `GUEST_COOKIE_SECRET` | yes | Any long random string. **Must** be set in prod — the default is `dev-insecure-guest-secret-change-in-prod` |
| `ADMIN_BASIC_USER` / `ADMIN_BASIC_PASSWORD` | yes | Gates `/admin`. Unset password = admin route 503s (fails closed) |
| `PUBLIC_APP_BASE_URL` | yes | The deployed frontend's URL — used for PDF QR codes and auto-minted share links |
| `CORS_ORIGINS` | yes | Comma-separated. Set to your real frontend domain(s), e.g. `https://yourdomain.com`. **Never a wildcard** — `allow_credentials=True` is on (guest cookie), and browsers reject wildcard+credentials anyway |
| `RATE_LIMIT_ENABLED` | yes | `true` in prod |
| `ENABLE_SCHEDULER` | yes | `true` in prod (this is what runs the nightly jobs) |
| `SENTRY_DSN` / `SENTRY_ENVIRONMENT` | recommended | Unset = disabled, never required to boot |
| `GOOGLE_MAPS_API_KEY`, `EBIRD_API_KEY`, `RAPIDAPI_KEY` | ingestion only | Only needed when re-running ingestion sources that use them; not required for the API to serve traffic |
| `ENABLE_OTA_SCRAPE` | no | Leave `false` unless you've reviewed the Playwright-based price-recheck scope (see CLAUDE.md known debt) |

### Frontend (Vercel)

| Var | Required | Notes |
|---|---|---|
| `NEXT_PUBLIC_API_BASE_URL` | yes | The deployed backend's public URL |
| `NEXT_PUBLIC_DATA_MODE` | yes | `live` in production (fixture mode is dev/test-only) |
| `NEXT_PUBLIC_SITE_URL` | yes | The frontend's own canonical URL — feeds `sitemap.xml`, `robots.txt`, and every SEO page's OG/JSON-LD `url` field |
| `NEXT_PUBLIC_SUPABASE_URL` / `NEXT_PUBLIC_SUPABASE_ANON_KEY` | yes | From Supabase project settings → API |
| `NEXT_PUBLIC_ENABLE_GALLERY` | no | Leave unset/`false` in prod — it's a dev-only component gallery route |

## 3 · Deploy: backend (Railway or Fly)

Both platforms build from `backend/Dockerfile`. **The build context must be
the repo root**, not `backend/` — the Dockerfile's own header comment
explains why (`pyproject.toml` declares `readme = "../README.md"`).

### Railway
1. New project → Deploy from GitHub repo.
2. Settings → Build → set **Root Directory** to the repo root (not
   `backend/`) so the build context is correct; set **Dockerfile Path** to
   `backend/Dockerfile`.
3. Add a Postgres plugin, or point `DATABASE_URL` at an external Neon/
   Supabase instance (recommended — gives you pgvector + branching/backups
   for free on Neon's free tier).
4. Set every env var from §2 in Railway's Variables tab.
5. Deploy. Railway auto-injects `$PORT`; the Dockerfile's `CMD` already
   reads it.
6. Mount a volume at `/repo/backend/data/raw` if you plan to run ingestion
   from this environment (see §5) — otherwise ingestion output only
   persists in Postgres, which is fine for a read-only production API.

### Fly.io
1. `fly launch` from the repo root, pointing `--dockerfile backend/Dockerfile`.
   Decline Fly's auto-detected Postgres if you're using Neon/Supabase.
2. `fly secrets set KEY=value` for every var in §2 (never put secrets in
   `fly.toml`).
3. `fly deploy`.
4. `fly volumes create raw_data --size 1` and mount it at
   `/repo/backend/data/raw` in `fly.toml` if running ingestion from this
   environment.

### Either platform: migrations
The Dockerfile's `CMD` runs `alembic upgrade head` before starting
`uvicorn` on every boot — migrations are applied automatically on deploy.
To run one manually (e.g., to check status before a deploy):
```bash
DATABASE_URL=... PII_ENCRYPTION_KEY=... SUPABASE_JWT_SECRET=... \
  uv run alembic -c backend/alembic.ini upgrade head
```
Rollback: `alembic downgrade -1` (one revision) — test this in staging
before ever relying on it in prod; some migrations (e.g. new NOT NULL
columns) are not cleanly reversible without a data-backfill step first.

## 4 · Deploy: frontend (Vercel)

1. Import the repo into Vercel. **Root Directory: `frontend/`**.
2. Framework preset: Next.js (auto-detected).
3. Set every `NEXT_PUBLIC_*` var from §2 in Vercel's Environment Variables
   (separately for Production/Preview if you want preview branches to point
   at a staging API).
4. Deploy. Vercel handles preview deployments per-PR automatically once
   connected to the GitHub repo — no extra config needed for that part.
5. Add your custom domain in Vercel's Domains tab; Vercel provisions HTTPS
   automatically (Let's Encrypt).

## 5 · Fresh-environment bootstrap (seed + ingestion)

A brand-new Postgres has zero rows. This is the exact sequence (proven live
during this session's own from-scratch KB rebuild — see PROGRESS.md):

```bash
cd backend
export DATABASE_URL=postgresql+asyncpg://...   # your real prod/staging DB
export PII_ENCRYPTION_KEY=... SUPABASE_JWT_SECRET=...

# 1. Schema
uv run alembic upgrade head

# 2. Foundational seed data -- cities, road_matrix, mode_rules, climate,
#    a handful of tag_vocab/taste_tags. WITHOUT THIS, city routing returns
#    zero candidates and every plan degenerates to 0 days (a real bug this
#    exact gap caused during Phase 9's live eval -- see PROGRESS.md).
uv run python3 -m ingestion.seed_loader

# 3. Full ingestion, offline-replayed from the committed raw cache
#    (data/raw/) -- zero live network, safe to run anytime:
for src in osm_overpass reddit archive_gutenberg unesco rtdc asi_tickets \
           fmdss_forest erail ihha mehrangarh_trust wikipedia_festivals \
           google_places rapid_booking wikidata wikivoyage; do
  uv run python3 -m ingestion run "$src" --offline
done

# 4. Reclassification passes (fixes source-side miscategorization --
#    additive, idempotent, safe to re-run):
uv run python3 -m ingestion.reclassify_experiences
uv run python3 -m ingestion.reclassify_wildlife_parks

# 5. Enrichment (mostly free/local; two steps below DO call Groq -- budget
#    accordingly, see the cost note under each):
uv run python3 -m ingestion.enrich.seed_tag_vocab          # local, free
uv run python3 -m ingestion.enrich.resolve_event_dates     # local, free
uv run python3 -m ingestion.enrich.scam_patterns_from_wikivoyage  # calls Groq (small, ~12 short completions)
uv run python3 -m ingestion.enrich.taste_tags               # calls Groq -- LARGE (one call per untagged entity, ~1000+ rows on a full KB). Budget-check first; this is the step CLAUDE.md's "one-off dev-time enrichment" rule is about -- consider doing it by hand/differently rather than burning the app's own daily quota.
uv run python3 -m ingestion.enrich.story_capsules            # calls Groq -- also large, same caveat

# 6. Embeddings (local sentence-transformers, zero API cost, but downloads
#    a ~100MB model on first run and is CPU-bound -- budget a few minutes):
uv run python3 ingestion/embed_pending.py

# 7. Verify
uv run python3 -m evals.run_query_bank   # expect >=95% (143/150+)
```

To add the Phase 9 §4.3 destinations beyond what `rtdc`/`osm_overpass`
already cover for the 8 core cities, see `ingestion/sources/osm_overpass.py`'s
`cities` dict — it's the pattern to extend for any new small destination
(bbox + the same offline/live run recipe above). As of this phase, Osian/
Khichan/Sambhar Lake have near-zero OSM tag coverage even at a widened
bbox — a real, open gap (see PROGRESS.md), not something this bootstrap
sequence can fix on its own.

## 6 · Budget-exhaustion behaviour (EC-F-04)

Already fully implemented, not something this phase needed to add:
hitting Groq's daily cap pauses the trip in place (never fails it),
publishes an SSE `notice` with `code=BUDGET_EXHAUSTED` and a real
`resume_at` ISO timestamp (`app/orchestrator/engine.py::_handle_budget_exhausted`),
and the frontend's `AdvisoryBanner` (wired into `generation-theatre.tsx` /
`clarify-flow.tsx`) surfaces it with copy like *"We've hit today's
free-tier ceiling — your plan resumes at \<time\>."* The trip auto-resumes
once quota resets (verified in `tests/test_p3_02_*.py`); no operator action
needed unless it's still stuck well past the reset time, in which case:
```bash
python3 -c "
import asyncio
from app.orchestrator import engine
from app.db.session import async_session_maker
asyncio.run(engine.resume('TRIP_ID_HERE', session_factory=async_session_maker))
"
```

## 7 · Incident basics

- **Sentry**: set `SENTRY_DSN` in both frontend and backend. Unhandled
  exceptions and 5xx responses show up there with the trip_id in context
  (backend logs are structured JSON with `trip_id` where applicable —
  `grep`/query by it directly if Sentry isn't configured yet).
- **A trip stuck mid-generation** (crashed worker, killed container mid-
  `SECTION_BUILD`, etc.): resume it — checkpointing is per-state
  (CLAUDE.md rule #6/#10), so this always picks up where it left off, never
  duplicates completed work:
  ```bash
  python3 -c "
  import asyncio
  from app.orchestrator import engine
  from app.db.session import async_session_maker
  asyncio.run(engine.resume('TRIP_ID_HERE', session_factory=async_session_maker))
  "
  ```
- **PII key rotation**: `backend/scripts/rotate_pii_key.py` — set
  `PII_ENCRYPTION_KEY` to the new key and `PII_ENCRYPTION_KEY_PREVIOUS` to
  the old one, run the script, then drop `PII_ENCRYPTION_KEY_PREVIOUS` once
  it confirms every row is re-encrypted.
- **A saved plan flags a tombstoned entity** (nightly link-recheck job):
  the affected trip gets `stale_entity_flags` on its `PlanRecord`; the
  one-tap replacement endpoint (`app/api/maintenance.py`) re-runs the
  stays agent scoped to just that city.
- **Manually trigger any nightly job** (don't wait for the 03:30/00:05/04:00
  UTC cron):
  ```bash
  python3 scripts/run_nightly_jobs.py all   # or: link-recheck | budget-audit | clarify-abandonment
  ```

## 8 · Backup policy

Neon and Supabase both do continuous/point-in-time backups on their free
tiers already (Neon: 24h history on free tier; Supabase: daily on free
tier) — verify this is actually enabled in your project's dashboard,
don't assume it. On top of that, a nightly `pg_dump` to your own storage
is cheap insurance:
```bash
# Add to any daily cron (Railway/Fly cron jobs, or a GitHub Actions
# scheduled workflow) -- outputs a timestamped compressed dump.
pg_dump "$DATABASE_URL" | gzip > "backup-$(date +%F).sql.gz"
# Upload wherever you keep backups (S3/R2/etc.) -- not committed to the repo.
```
Retention: keep at least 7 daily + 4 weekly. Test a restore at least once
before you need it for real (`gunzip -c backup-X.sql.gz | psql "$RESTORE_DATABASE_URL"`
against a scratch database, never the live one).

## 9 · Production smoke suite

Run once immediately after every deploy:
```bash
python3 backend/scripts/prod_smoke.py https://api.yourdomain.com
```
Exercises: `/healthz`, a real trip creation (real live LLM spend, small),
CLARIFY auto-answered to DONE, PDF export, ICS export, share-link create +
resolve. Prints per-step timings and the real `trip_id` — paste both into
PROGRESS.md as the "real end-to-end plan generated in prod" evidence
(§6 acceptance criterion).

Also manually trigger the budget-exhaustion UX once in staging (EC-F-04 in
the wild, per §6): temporarily lower the Groq daily cap check (or just
observe it naturally if staging shares the same Groq key as a busy dev
environment) and confirm the pause/resume banner actually renders as
described in §6 above, not just in the automated test suite.

## 10 · Rollback

Vercel and Railway/Fly both keep prior deploys — use their dashboard/CLI
"rollback to previous deployment" rather than a git revert + redeploy
(faster, and doesn't require a new migration run). If the rollback target
predates a migration that's already been applied to prod Postgres, run the
matching `alembic downgrade` **before** rolling back the app code, not
after — the older app code won't know about newer columns/tables.

# PROGRESS — running ledger between phase sessions

Append-only. Each completed phase adds one entry using the template below. This file is the *only* memory carried between AI sessions — write it for a stranger.

---

## Entry template

```markdown
## [YYYY-MM-DD] Phase N — <title> ✅
- **Shipped:** <bullet list of what now exists, with key file paths>
- **Deviations from the phase plan:** <what changed and why, or "none">
- **Known debt / TODOs left behind:** <or "none">
- **Verify with:** <exact commands that prove the acceptance criteria still pass>
```

---



## [2026-07-15] Phase 0 — Foundations & the Schema Contract ✅
- **Shipped:** 
  - Monorepo scaffold (`.gitignore`, `.editorconfig`, `README.md`, `.env.example`).
  - Backend tooling and directory structure (`pyproject.toml`, `ruff.toml`, `main.py`, `settings.py`) utilizing `uv` for package management.
  - Pydantic models for the schema contract (`traveller.py`, `plan.py`, `kb.py`) accurately reflecting §5 and §8 of the problem statement.
  - Python scripts (`export_schemas.py`) to export Pydantic models to JSON schemas into `shared/schemas/`.
  - Next.js 15 frontend scaffold (`frontend/`) configured to automatically generate TypeScript types (`lib/types/`) using `json-schema-to-typescript`.
  - Docker Compose (`docker-compose.yml`) providing a healthy PostgreSQL (`pgvector/pgvector:pg16`) database, the API, and a worker placeholder.
  - Automated testing suite (`backend/tests/test_contract.py`) for the contracts.
  - GitHub Actions CI workflow (`.github/workflows/ci.yml`) including a schema-drift check.
- **Deviations from the phase plan:** Minor build system correction where `hatchling` needed `packages = ["app"]` specified in `pyproject.toml` to correctly build the backend.
- **Known debt / TODOs left behind:** None.
- **Verify with:** 
  - `cd backend && uv run pytest`
  - `cd frontend && pnpm run build`
  - `docker compose -f backend/docker-compose.yml up -d`
  - `curl localhost:8000/healthz`

## [2026-07-15] Phase 0 Evals — Contract Enforcement ✅
- **Shipped:** 
  - Implementation of full evaluation suite testing contract integrity (`backend/tests/`).
  - `test_p0_01_contract.py`: Programmatically asserts schema completeness against Section 5 tables in `problemstatement1.md`.
  - `test_contract.py`: Ensures Pydantic serialization roundtripping, strong slot semantics (inferred requires confidence, explicit requires value), and forces all recommendation models to inherit `NodeMeta`.
  - `test_p0_04_05_ts_drift.py`: End-to-end verification that generated TypeScript schemas don't drift from backend source and successfully compile with `tsc`.
  - `test_p0_06_hygiene.py`: Validates absence of secrets using recursive git grep matching `sk-` / `gsk_`.
  - `test_p0_08_infra.py`: Performs idempotent Docker compose boot cycle validation ensuring PostgreSQL and API health endpoints are accessible within 60s.
- **Deviations from the phase plan:** Minor fallback handling required to test TS drift on a fresh git repository.
- **Known debt / TODOs left behind:** None.
- **Verify with:** 
  - `cd backend && .venv/bin/pytest backend/tests/`

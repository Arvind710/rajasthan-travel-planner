# Production image for the API (+ in-process scheduler, ENABLE_SCHEDULER=true
# -- see Docs/architecture.md's "one service until scale demands more").
#
# Build context MUST be the REPO ROOT, not backend/ -- pyproject.toml
# declares `readme = "../README.md"` (see PROGRESS.md's Phase 0/1 remediation
# entry for why this bit the dev docker-compose before): a build context of
# just backend/ can never see that file.
#
#   docker build -f backend/Dockerfile -t travel-planner-api .
#
# Railway/Fly: point the service's Dockerfile path at backend/Dockerfile
# with the build context set to the repo root (both platforms support a
# non-root build context; see Docs/runbook.md).

FROM python:3.12-slim AS base

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpango-1.0-0 libpangocairo-1.0-0 libgdk-pixbuf-2.0-0 libffi-dev \
    # WeasyPrint (PDF export, app/export/pdf.py) needs these at runtime.
    # NOTE: libgdk-pixbuf-2.0-0 (hyphenated), not the older libgdk-pixbuf2.0-0
    # -- Debian renamed the binary package as of trixie; the old name has no
    # installation candidate on python:3.12-slim now that it tracks trixie.
    shared-mime-info fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

WORKDIR /repo
COPY README.md ./README.md
COPY backend/pyproject.toml backend/uv.lock ./backend/
WORKDIR /repo/backend
# --no-install-project first: cache the dependency layer separately from
# app code, so an app-only change doesn't re-resolve/re-download ~80 deps.
RUN uv sync --frozen --no-install-project --no-dev

WORKDIR /repo
COPY backend/ ./backend/
WORKDIR /repo/backend
RUN uv sync --frozen --no-dev

ENV PATH="/repo/backend/.venv/bin:$PATH"

# Cloud-run/Railway/Fly all inject $PORT; default to 8000 for local `docker run`.
ENV PORT=8000
EXPOSE 8000

# Non-root: least-privilege runtime user.
RUN useradd --create-home --uid 1000 appuser && chown -R appuser:appuser /repo
USER appuser

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",8000)}/healthz')" || exit 1

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]

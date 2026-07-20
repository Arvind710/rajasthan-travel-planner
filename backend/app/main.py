import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.admin.router import router as admin_router
from app.api.account import router as account_router
from app.api.events import router as events_router
from app.api.exports import router as exports_router
from app.api.maintenance import router as maintenance_router
from app.api.sharing import router as sharing_router
from app.api.trips import router as trips_router
from app.observability import configure_json_logging, init_sentry
from app.rate_limit import compute_retry_after, limiter
from app.security_middleware import (
    body_size_limit_middleware,
    security_headers_middleware,
)
from app.settings import settings

configure_json_logging()
init_sentry()

if settings.GUEST_COOKIE_SECRET == "dev-insecure-guest-secret-change-in-prod":
    # A known HMAC secret makes every guest cookie forgeable, which lets an
    # attacker adopt (steal) any guest's trips the moment they log in
    # (POST /auth/adopt trusts the cookie's guest_id). Loud warning rather
    # than fail-fast so dev/test keeps working, but a real deployment must
    # set GUEST_COOKIE_SECRET.
    import logging as _logging

    _logging.getLogger(__name__).warning(
        "GUEST_COOKIE_SECRET is the insecure built-in default -- guest sessions are "
        "forgeable. Set a real GUEST_COOKIE_SECRET before deploying."
    )


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    if settings.ENABLE_SCHEDULER:
        from app.jobs.registry import start_scheduler, stop_scheduler

        start_scheduler()
        yield
        stop_scheduler()
    else:
        yield


app = FastAPI(
    title="Travel Planner API",
    description="Backend for AI-Powered Multi-Agent Travel Planner for Rajasthan",
    version="0.1.0",
    lifespan=_lifespan,
)

app.state.limiter = limiter


@app.exception_handler(RateLimitExceeded)
async def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    # §6 acceptance criterion: 429 + `Retry-After` + friendly copy the
    # frontend can render directly (EC-I-06).
    headers = {}
    retry_after = compute_retry_after(request)
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return JSONResponse(
        status_code=429,
        content={
            "error": "rate_limited",
            "message": "You've hit the limit for now -- please try again shortly, or continue an existing trip.",
        },
        headers=headers,
    )


# The Next.js frontend runs on its own dev port (3000/3100) and, in
# production, its own domain — every live-mode request is cross-origin.
# CORS_ORIGINS overrides the dev-port default for deployment; a real
# deployment MUST set it to its actual frontend domain(s) (Phase 8 §4.5
# security pass -- nothing enforces that automatically).
_default_origins = "http://localhost:3000,http://127.0.0.1:3000,http://localhost:3100,http://127.0.0.1:3100"
app.add_middleware(
    CORSMiddleware,
    # strip() so `CORS_ORIGINS="https://a.com, https://b.com"` (a natural way
    # to write the list) doesn't silently produce a never-matching " https://b.com".
    allow_origins=[o.strip() for o in os.environ.get("CORS_ORIGINS", _default_origins).split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
    # Phase 8 §4.3: the guest-session cookie (`app/auth.py`) is httpOnly and
    # must round-trip on cross-origin requests -- browsers refuse to send/
    # accept cookies cross-origin without this, and the frontend client
    # requests it via `credentials: "include"`.
    allow_credentials=True,
)
app.add_middleware(SlowAPIMiddleware)
app.middleware("http")(security_headers_middleware)
app.middleware("http")(body_size_limit_middleware)

app.include_router(trips_router)
app.include_router(account_router)
app.include_router(sharing_router)
app.include_router(exports_router)
app.include_router(maintenance_router)
app.include_router(events_router)
app.include_router(admin_router)


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {
        "status": "ok",
        "version": app.version,
        "git_sha": "unknown"
    }

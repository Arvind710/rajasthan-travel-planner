"""Phase 8 §4.5 security pass: response security headers + a request body
size cap (EC-I-09/EC-A-16). Plain ASGI/Starlette middleware, no new
dependency.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

MAX_BODY_BYTES = 10 * 1024 * 1024  # 10 MB (EC-I-09)

_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    # CSP tuned to not break FastAPI's own Swagger UI (/docs) or /admin's
    # inline styles -- an API surface that also happens to serve a couple of
    # small HTML pages, not a full consumer frontend (that's the Next.js app,
    # deployed separately, with its own CSP).
    "Content-Security-Policy": (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "frame-ancestors 'none'"
    ),
    # "HSTS ready" per phase-8 §4.5 -- inert over plain HTTP (dev), effective
    # the moment this sits behind TLS in production.
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
}


async def security_headers_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    for key, value in _SECURITY_HEADERS.items():
        response.headers.setdefault(key, value)
    return response


async def body_size_limit_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > MAX_BODY_BYTES:
                return JSONResponse(
                    status_code=413,
                    content={"error": "payload_too_large", "message": "Request body exceeds the 10 MB limit."},
                )
        except ValueError:
            pass  # a malformed header is a client quirk, not grounds to reject
    return await call_next(request)

"""Phase 8 §4.3: guest-first auth.

Planning never requires an account -- every trip-scoped endpoint continues
to treat `trip_id` itself as the bearer capability (an unguessable UUID),
exactly as it did before this phase. Auth exists only to let a user *save*
trips across devices/sessions:

- A guest gets an anonymous UUID in a signed httpOnly cookie on first visit
  (`get_or_mint_guest_id`), stamped onto every trip they create.
- Supabase issues a JWT on login (Google / email magic link, both handled
  entirely client-side by Supabase Auth); this backend only verifies it
  (`require_user`/`get_current_user_id`) -- it never talks to Supabase.
- `POST /auth/adopt` atomically transfers ownership of the guest's
  pre-login trips to the now-logged-in user (EC-I-02).
"""

from __future__ import annotations

import jwt
from fastapi import Header, HTTPException, Request, Response

from app.security.guest_session import (
    mint_guest_cookie_value,
    verify_guest_cookie_value,
)
from app.settings import settings


def _decode_supabase_jwt(token: str) -> str:
    if not settings.SUPABASE_JWT_SECRET:
        raise HTTPException(status_code=503, detail="auth is not configured on this deployment")
    try:
        payload = jwt.decode(
            token,
            settings.SUPABASE_JWT_SECRET,
            algorithms=["HS256"],
            audience="authenticated",
            options={"verify_aud": True},
        )
    except jwt.PyJWTError as e:
        raise HTTPException(status_code=401, detail=f"invalid or expired token: {e}") from e
    sub = payload.get("sub")
    if not sub:
        raise HTTPException(status_code=401, detail="token missing subject claim")
    return str(sub)


async def get_current_user_id(authorization: str | None = Header(default=None)) -> str | None:
    """Optional auth: None for a guest request. Never raises on a missing
    header -- routes that must be logged-in use `require_user` instead."""
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    return _decode_supabase_jwt(token)


async def require_user(authorization: str | None = Header(default=None)) -> str:
    user_id = await get_current_user_id(authorization)
    if user_id is None:
        raise HTTPException(status_code=401, detail="login required")
    return user_id


def get_or_mint_guest_id(request: Request, response: Response) -> str:
    """EC-I-01: if the cookie is missing/tampered, a fresh guest identity is
    minted rather than trusted -- a cleared-cookie trip becomes a fresh
    guest, never someone else's."""
    raw = request.cookies.get(settings.GUEST_COOKIE_NAME)
    guest_id = verify_guest_cookie_value(raw) if raw else None
    if guest_id is not None:
        return guest_id
    cookie_value = mint_guest_cookie_value()
    guest_id = cookie_value.split(".", 1)[0]
    response.set_cookie(
        settings.GUEST_COOKIE_NAME,
        cookie_value,
        httponly=True,
        samesite="lax",
        secure=True,
        max_age=60 * 60 * 24 * 365,
    )
    return guest_id


def read_guest_id(request: Request) -> str | None:
    """Read-only variant (no cookie minted) -- used where "no guest session"
    is a meaningful, distinct answer (e.g. `/auth/adopt` with nothing to
    adopt), not something to paper over with a brand-new identity."""
    raw = request.cookies.get(settings.GUEST_COOKIE_NAME)
    return verify_guest_cookie_value(raw) if raw else None

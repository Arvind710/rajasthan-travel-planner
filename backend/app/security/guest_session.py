"""Phase 8 §4.3: "anonymous UUID in a signed httpOnly cookie (already
implicit -- formalize)". A guest's cookie value is `<uuid>.<hmac>` so a
tampered/forged guest_id (which would otherwise let one guest impersonate
another's trips for adoption purposes) is rejected rather than trusted.
No new dependency -- stdlib `hmac`/`hashlib` is plenty for a single signed
opaque token.
"""

from __future__ import annotations

import hashlib
import hmac
import uuid

from app.settings import settings


def _sign(guest_id: str) -> str:
    digest = hmac.new(settings.GUEST_COOKIE_SECRET.encode(), guest_id.encode(), hashlib.sha256).hexdigest()
    return digest[:32]  # truncated -- this is a tamper check, not a MAC needing full strength


def mint_guest_cookie_value() -> str:
    guest_id = str(uuid.uuid4())
    return f"{guest_id}.{_sign(guest_id)}"


def verify_guest_cookie_value(cookie_value: str) -> str | None:
    """Returns the guest_id if the signature is valid, else None (treated as
    "no guest session" -- a fresh one is minted, never trusted as-is)."""
    if "." not in cookie_value:
        return None
    guest_id, _, sig = cookie_value.partition(".")
    if not sig or not hmac.compare_digest(sig, _sign(guest_id)):
        return None
    return guest_id

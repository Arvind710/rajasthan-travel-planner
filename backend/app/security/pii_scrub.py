"""Phase 8 §4.5 / EC-I-08: "a PII-pattern scrubber runs before any log/trace
write". Scoped narrowly to free-text *messages* (error/notice event text,
log lines) -- never applied to composed plan content, which legitimately
contains real KB-sourced phone numbers (emergency contacts, tourist
helplines) that must not be mangled.
"""

from __future__ import annotations

import re

REDACTED = "[REDACTED]"

# Indian passport: one letter + 7 digits (e.g. K9137001). Also covers the
# generic "LETTER+7-8 digits" shape used by several other document ids.
_PASSPORT_RE = re.compile(r"\b[A-PR-WY][0-9]{7,8}\b")
# Indian mobile numbers (10 digits, optionally +91-prefixed) and generic
# 10-digit runs that read as a phone number in context.
_PHONE_RE = re.compile(r"\b(?:\+?91[-\s]?)?[6-9]\d{9}\b")

_PATTERNS = (_PASSPORT_RE, _PHONE_RE)


def scrub_text(text: str) -> str:
    """Redacts passport-like and phone-like substrings from a free-text
    message. Idempotent and safe to call on any string."""
    out = text
    for pattern in _PATTERNS:
        out = pattern.sub(REDACTED, out)
    return out


def scrub_event_payload(payload: dict) -> dict:
    """Applied only to the free-text `message` field of error/notice-style
    event payloads before they're persisted to `agent_traces` -- never to
    plan-content event types (`section_ready`/`plan_delta`/`done`), whose
    `message`-shaped fields are curated composer output, not raw user text."""
    if payload.get("type") not in ("error", "notice", "agent_status"):
        return payload
    message = payload.get("message")
    if isinstance(message, str):
        scrubbed = scrub_text(message)
        if scrubbed != message:
            payload = {**payload, "message": scrubbed}
    return payload

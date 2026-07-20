# Privacy & Data Handling

> Phase 8 §4.5 deliverable. This is the authoritative retention/PII policy this codebase actually implements — every claim below cites the code that enforces it, so this document rots visibly (not silently) if the implementation drifts.

## 1. Guest-first by design

Planning a trip never requires an account. A first-time visitor gets an anonymous UUID in a signed, httpOnly cookie (`app/auth.py::get_or_mint_guest_id`, cookie name `GUEST_COOKIE_NAME`, HMAC-signed via `app/security/guest_session.py` — tampering is rejected, not trusted). Every trip created while guest carries that `guest_id` (`trips.guest_id`), not any personal identifier.

Logging in (Supabase Auth — Google or email magic link, client-side only) only ever *adds* the ability to save trips across devices; it never gates the ability to plan one. `POST /api/v1/auth/adopt` atomically transfers ownership of the guest's pre-login trips to the account (`app/api/account.py`), race-safe under concurrent adoption attempts (EC-I-02).

## 2. What we collect

- **The trip itself**: your natural-language messages, the structured `TravellerProfile` extracted from them, and the generated plan. Stored in Postgres (`trips`, `plans`, `traveller_profiles`).
- **Nothing beyond the plan for sharing**: a share link (`POST /trips/{id}/share`) exposes the plan document only — never an owner's name, account id, or guest id (`app/sharing.py::build_shared_payload`).
- **No payment or booking data**: this product never collects payment details or completes bookings on a user's behalf (a deliberate non-goal — see `Docs/edgecase.md` EC-J-12).

## 3. Encryption at rest

The following `traveller_profiles` fields are encrypted at rest with Fernet (AES-128-CBC + HMAC) before being written, and are the **only** fields this policy currently covers (`app/security/pii_crypto.py::ENCRYPTED_PROFILE_FIELD_PATHS`):

| Field | Why |
|---|---|
| `fundamentals.travel_dates` | Can reveal travel patterns/absence from home |
| `fundamentals.origin` | Personal location data |
| `party.group_composition` | Who you're travelling with |
| `party.nationality` | Passport-adjacent personal data |
| `party.health` | Health information |
| `party.special_occasion` | Personal/sensitive context (e.g. honeymoon, bereavement trip) |

Decryption happens only in "profile agent context" — the code paths that need the real value to build a plan (`app/orchestrator/profile_store.py::load_decrypted_profile`). The encryption key (`PII_ENCRYPTION_KEY`) is a required environment variable with **no plaintext fallback**: the application fails to start without it (`app/settings.py`, EC-I-11). Key material is never committed to the repository.

**Key rotation procedure** (`scripts/rotate_pii_key.py`): generate a new key, deploy with both `PII_ENCRYPTION_KEY` (new) and `PII_ENCRYPTION_KEY_PREVIOUS` (old) set so the app keeps decrypting old rows immediately, run the script to re-encrypt every row onto the new key, then drop `PII_ENCRYPTION_KEY_PREVIOUS` once it reports zero rows outstanding.

## 4. PII in logs, traces, and telemetry

A PII-pattern scrubber (passport-shaped tokens, phone numbers — `app/security/pii_scrub.py`) runs on every free-text event message before it is persisted to `agent_traces` or written to structured logs (`app/observability.py::JsonFormatter`), and on every Sentry event before it leaves the process (`app/observability.py::init_sentry`'s `before_send`). This is separate from and in addition to the field-level encryption above.

## 5. Retention & deletion

- **Authenticated accounts**: `DELETE /api/v1/me` cascades every trip the account owns — and everything that references those trips (profiles, plans, agent traces, LLM call logs, share tokens, feedback) — via `ON DELETE CASCADE` foreign keys, atomically, in one transaction. A generation in progress is cancelled at its next state boundary first (`app/api/account.py::cancel_and_delete_trip`, EC-I-07). The call is idempotent: deleting twice is a no-op both times.
- **Guests**: `DELETE /api/v1/trips/{trip_id}` deletes a single trip using the trip id itself as the capability (the same model every other trip endpoint in this API uses) — no account required.
- **Share links**: revoked immediately via `POST /trips/{id}/share/revoke` (effective on the very next request, ≤1 request lag); a revoked or expired link serves zero plan data (HTTP 410).
- We do not currently run a fixed-duration auto-expiry on trips that are never explicitly deleted — a guest who clears cookies orphans their trip (unrecoverable by design, since the guest_id was the only pointer to it; the trip itself is never enumerable without its unguessable id — EC-I-01).

## 6. Third-party LLM providers

- **Groq** (`llama-3.3-70b-versatile`/`llama-3.1-8b-instant`): used for all extraction/reasoning except the taste critic. Groq's stated data-retention policy for API traffic does not train on customer data by default; no opt-in training is enabled for this project.
- **OpenAI** (`gpt-4o-mini`, Taste Critic only, capped at $0.05/plan): API-tier usage is excluded from model training by OpenAI's default API terms; no opt-in training is enabled for this project.
- Neither provider ever receives more than the trip's own profile/plan-in-progress content — no cross-user data, no data from other trips.

## 7. Other hardening relevant to privacy

- Rate limiting (`app/rate_limit.py`) on trip creation, messages, and shared-link reads reduces the blast radius of any single compromised/scraping client.
- CORS is locked to configured frontend origins (`CORS_ORIGINS` env var) with credentials enabled only for those origins.
- Security headers (CSP, `X-Frame-Options`, `X-Content-Type-Options`, HSTS-ready) are applied to every response (`app/security_middleware.py`).
- Request bodies are capped at 10 MB; the prompt/message text itself is capped at 8,000 characters with a friendly truncation notice rather than silent data loss (EC-I-09).

## 8. Contact / questions

This is a student/portfolio project (Docs/problemstatement1.md), not a commercial service with a formal privacy contact process. Treat this document as the ground truth for what the code does today; if it and the code ever disagree, the code wins and this document needs a fix.

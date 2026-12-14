from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str
    GROQ_API_KEY: str | None = None
    OPENAI_API_KEY: str | None = None
    # Optional: enables the Groq -> Gemini live-mode fallback (BudgetExhausted
    # / provider errors reroute to gemini-2.0-flash). Absent = no fallback.
    GEMINI_API_KEY: str | None = None
    # Default provider since 2026-12: Claude. The gateway's tiers are logical
    # (large / small / verify); under "anthropic" every tier is served by
    # CLAUDE_MODEL. "groq" keeps the original free-tier wiring for reference.
    LLM_PROVIDER: Literal["anthropic", "groq"] = "anthropic"
    ANTHROPIC_API_KEY: str | None = None
    CLAUDE_MODEL: str = "claude-haiku-5-5"
    CLAUDE_EFFORT: Literal["low", "medium", "high"] = "low"

    LLM_MODE: Literal["live", "record", "replay"] = "live"
    LLM_FIXTURES_DIR: str = "tests/fixtures/llm"

    # Phase 5 §4.8: optional live price re-check for top stay picks only
    # (<=10 Playwright pages) -- off by default. The decision function this
    # would feed (app.agents.verify.check_price_conflict) is real and
    # tested; the Playwright fetch itself is a documented, deliberately
    # out-of-scope integration for this pass (see PROGRESS.md).
    ENABLE_OTA_SCRAPE: bool = False

    # Item #1 (semantic ranking): when on, the section agents embed a natural-
    # language "what this traveller is after" query and blend cosine similarity
    # against each candidate's stored embedding into hybrid_rank's `v_score`
    # arm (which is inert otherwise). Default OFF because turning it on is
    # deliberately a controlled operation: it (a) requires the KB's `embedding`
    # column to be backfilled (scripts/backfill_embeddings.py), (b) lazily
    # loads a ~130MB sentence-transformer into the API process (size the
    # container -- see the OOM history in CLAUDE.md rule #13), and (c) changes
    # ranking, so it is payload-affecting and needs a golden-fixture re-record
    # (rule #2). With it off, or wherever an embedding is missing, scoring is
    # byte-identical to before.
    ENABLE_SEMANTIC_RANKING: bool = False
    # Bumped whenever the embedding model/text-composition changes so a partial
    # re-embed can be detected; retrieve.similar refuses mixed versions.
    EMBEDDING_VERSION: int = 1

    # Phase 8 §4.3: Supabase Auth. JWTs are verified locally against this
    # legacy HS256 project secret (Supabase's documented self-verification
    # method) -- no network call to Supabase needed per request.
    SUPABASE_JWT_SECRET: str | None = None

    # Phase 8 §4.5/EC-I-11: Fernet key for traveller_profiles sensitive-field
    # encryption. Required (like DATABASE_URL above) -- the app fails to
    # even construct `Settings()` without it, matching "boot fails fast on
    # absent key, no plaintext fallback" as literally as this repo's existing
    # required-settings convention allows. PREVIOUS is only set during a
    # key-rotation window so rows written with the old key still decrypt
    # (see scripts/rotate_pii_key.py).
    PII_ENCRYPTION_KEY: str
    PII_ENCRYPTION_KEY_PREVIOUS: str | None = None

    # Phase 8 §4.3: name of the signed, httpOnly guest-session cookie.
    GUEST_COOKIE_NAME: str = "rtp_guest"
    GUEST_COOKIE_SECRET: str = "dev-insecure-guest-secret-change-in-prod"

    # Phase 8 §4.4: HTTP basic auth for /admin.
    ADMIN_BASIC_USER: str = "admin"
    ADMIN_BASIC_PASSWORD: str | None = None

    # Phase 8 §4.5: rate limiting toggle (tests/CI can disable to avoid
    # flakiness in unrelated suites that hammer the same endpoints).
    RATE_LIMIT_ENABLED: bool = True

    # Phase 8 §4.5: Sentry (both apps) -- unset means disabled, never a
    # hard requirement to boot.
    SENTRY_DSN: str | None = None
    SENTRY_ENVIRONMENT: str = "development"

    # Phase 8 §4.1/§4.2: base URL the PDF export's QR code and any
    # auto-minted share link point at (the frontend's read-only /s/<token>
    # route lives here, not on this API).
    PUBLIC_APP_BASE_URL: str = "http://localhost:3000"

    # Phase 8 §4.5: starts the real APScheduler (app/jobs/registry.py) as
    # part of the FastAPI app lifecycle. Off by default -- tests import
    # `app.main` freely and must never accidentally bind a scheduler to a
    # per-test event loop (see registry.py's docstring).
    ENABLE_SCHEDULER: bool = False

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

settings = Settings()

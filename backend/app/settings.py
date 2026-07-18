from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str
    GROQ_API_KEY: str | None = None
    OPENAI_API_KEY: str | None = None

    LLM_MODE: Literal["live", "record", "replay"] = "live"
    LLM_FIXTURES_DIR: str = "tests/fixtures/llm"

    # Phase 5 §4.8: optional live price re-check for top stay picks only
    # (<=10 Playwright pages) -- off by default. The decision function this
    # would feed (app.agents.verify.check_price_conflict) is real and
    # tested; the Playwright fetch itself is a documented, deliberately
    # out-of-scope integration for this pass (see PROGRESS.md).
    ENABLE_OTA_SCRAPE: bool = False

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

settings = Settings()

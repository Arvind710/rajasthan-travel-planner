from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str
    GROQ_API_KEY: str | None = None
    OPENAI_API_KEY: str | None = None

    LLM_MODE: Literal["live", "record", "replay"] = "live"
    LLM_FIXTURES_DIR: str = "tests/fixtures/llm"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

settings = Settings()

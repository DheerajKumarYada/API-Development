"""
Application configuration.

All settings are loaded from environment variables (or a local .env file
during development). Nothing here is hardcoded so the service can be
pointed at OpenAI, Anthropic, or Gemini without touching code.
"""
from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- LLM provider selection ---
    llm_provider: Literal["openai", "anthropic", "gemini"] = Field(default="openai")

    # --- API keys (only the one matching llm_provider needs to be set) ---
    openai_api_key: str | None = Field(default=None)
    anthropic_api_key: str | None = Field(default=None)
    gemini_api_key: str | None = Field(default=None)

    # --- Model names (overridable so bumping model versions doesn't need a code change) ---
    openai_model: str = Field(default="gpt-4o-mini")
    anthropic_model: str = Field(default="claude-3-5-haiku-20241022")
    gemini_model: str = Field(default="gemini-1.5-flash")

    # --- LLM call behavior ---
    llm_temperature: float = Field(default=0.1)  # low temp -> deterministic-ish JSON
    llm_max_tokens: int = Field(default=800)
    llm_timeout_seconds: float = Field(default=20.0)
    llm_max_retries: int = Field(default=2)

    # --- Caching ---
    cache_enabled: bool = Field(default=True)
    cache_ttl_seconds: int = Field(default=3600)
    cache_max_size: int = Field(default=1000)

    # --- App / API ---
    app_env: Literal["development", "production", "test"] = Field(default="development")
    log_level: str = Field(default="INFO")
    api_key: str | None = Field(default=None)  # optional shared-secret auth for this API itself

    # --- Cost tracking (USD per 1K tokens, approximate, override as pricing changes) ---
    openai_price_input_per_1k: float = Field(default=0.00015)
    openai_price_output_per_1k: float = Field(default=0.0006)
    anthropic_price_input_per_1k: float = Field(default=0.0008)
    anthropic_price_output_per_1k: float = Field(default=0.004)
    gemini_price_input_per_1k: float = Field(default=0.000075)
    gemini_price_output_per_1k: float = Field(default=0.0003)


@lru_cache
def get_settings() -> Settings:
    """Settings are cached so we parse the environment only once per process."""
    return Settings()

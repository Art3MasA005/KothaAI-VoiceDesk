"""All provider names, model ids, URLs and secrets come from the environment (CLAUDE.md rule 6)."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openrouter_api_key: str = ""
    llm_model: str = ""
    embedding_model: str = ""
    stt_provider: str = "soniox"
    tts_provider: str = "edge"
    supabase_url: str = ""
    database_url: str = ""
    backend_url: str = ""
    n8n_webhook_url: str = ""
    n8n_webhook_secret: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()

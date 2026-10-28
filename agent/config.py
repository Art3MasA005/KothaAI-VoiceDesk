"""Settings for the agent process (voice worker, textmode). Deployed apart from the backend,
so it reads its own env instead of importing backend config."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict

from agent_core.llm import LLMConfig


class AgentSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openrouter_api_key: str = ""
    openrouter_base_url: str = ""
    llm_model: str = ""
    llm_reasoning: str = ""
    backend_url: str = ""
    agent_shared_secret: str = ""

    def llm_config(self) -> LLMConfig:
        return LLMConfig(
            base_url=self.openrouter_base_url,
            api_key=self.openrouter_api_key,
            model=self.llm_model,
            reasoning=self.llm_reasoning,
        )

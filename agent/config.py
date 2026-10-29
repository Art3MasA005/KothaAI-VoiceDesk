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
    livekit_agent_name: str = "kothabot"
    # pipeline = separate STT -> LLM (OpenRouter) -> TTS.
    # gemini_live = one Gemini Live model hears the audio and answers in its own voice.
    voice_mode: str = "gemini_live"  # see docs/decisions.md
    google_api_key: str = ""
    gemini_live_model: str = "gemini-3.1-flash-live-preview"
    gemini_voice: str = ""  # empty = the model's default voice
    stt_provider: str = "soniox"  # soniox | deepgram
    tts_provider: str = "edge"  # edge | sarvam
    soniox_api_key: str = ""
    soniox_model: str = "stt-rt-v5"
    stt_language_hints: str = "bn,en"  # comma-separated, Soniox
    deepgram_api_key: str = ""
    deepgram_model: str = "nova-3"
    deepgram_language: str = "bn"
    sarvam_api_key: str = ""
    sarvam_model: str = "bulbul:v3"
    sarvam_speaker: str = "shubh"
    sarvam_language: str = "bn-IN"
    edge_tts_voice: str = "bn-BD-NabanitaNeural"
    # Turn-taking knobs (seconds). Tuned against measured latency; see eval/voice_latency_report.py
    endpointing_min_delay: float = 0.4
    endpointing_max_delay: float = 2.5
    interruption_min_duration: float = 0.15
    # 0 = any speech past min_duration pauses the agent (fast barge-in); a brief backchannel then
    # resumes via false_interruption_timeout. Raise it only if measurements show the need.
    interruption_min_words: int = 0
    interruption_mode: str = "vad"  # vad | adaptive
    false_interruption_timeout: float = 0.8
    # PRD S10: calls end after this long; the backend refuses tool calls past it too.
    max_call_seconds: int = 480
    turn_detection: str = "stt"  # stt | vad | empty = let LiveKit choose

    def llm_config(self) -> LLMConfig:
        return LLMConfig(
            base_url=self.openrouter_base_url,
            api_key=self.openrouter_api_key,
            model=self.llm_model,
            reasoning=self.llm_reasoning,
        )

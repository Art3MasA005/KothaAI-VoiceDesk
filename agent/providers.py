"""STT and TTS providers chosen from config, so a provider that ends its free tier can be swapped
by changing .env, with no code change (PRD Section 2, CLAUDE.md rule 6)."""

from __future__ import annotations

from typing import Any

from livekit.agents import stt, tts
from livekit.plugins import deepgram, google, openai, sarvam, soniox

from agent.config import AgentSettings
from agent.edge_tts_plugin import EdgeTTS
from agent_core.llm import extra_body


class ProviderConfigError(ValueError):
    """A provider is selected but its key or name is missing/unknown."""


def build_stt(settings: AgentSettings, http_session=None, provider: str | None = None) -> stt.STT:
    """`http_session` lets scripts outside a LiveKit job (the benchmark) supply their own;
    `provider` overrides STT_PROVIDER so the benchmark can compare both from one config."""
    provider = (provider or settings.stt_provider).lower()
    session = {"http_session": http_session} if http_session is not None else {}
    if provider == "soniox":
        if not settings.soniox_api_key:
            raise ProviderConfigError("STT_PROVIDER=soniox needs SONIOX_API_KEY")
        hints = [h.strip() for h in settings.stt_language_hints.split(",") if h.strip()]
        return soniox.STT(
            api_key=settings.soniox_api_key,
            params=soniox.STTOptions(model=settings.soniox_model, language_hints=hints or None),
            **session,
        )
    if provider == "deepgram":
        if not settings.deepgram_api_key:
            raise ProviderConfigError("STT_PROVIDER=deepgram needs DEEPGRAM_API_KEY")
        return deepgram.STT(
            api_key=settings.deepgram_api_key,
            model=settings.deepgram_model,
            language=settings.deepgram_language,
            **session,
        )
    raise ProviderConfigError(f"unknown STT_PROVIDER {provider!r} (soniox | deepgram)")


def build_tts(settings: AgentSettings) -> tts.TTS:
    provider = settings.tts_provider.lower()
    if provider == "edge":
        return EdgeTTS(voice=settings.edge_tts_voice)
    if provider == "sarvam":
        if not settings.sarvam_api_key:
            raise ProviderConfigError("TTS_PROVIDER=sarvam needs SARVAM_API_KEY")
        return sarvam.TTS(
            api_key=settings.sarvam_api_key,
            target_language_code=settings.sarvam_language,
            model=settings.sarvam_model,
            speaker=settings.sarvam_speaker,
        )
    raise ProviderConfigError(f"unknown TTS_PROVIDER {settings.tts_provider!r} (edge | sarvam)")


def build_voice_models(settings: AgentSettings) -> dict[str, Any]:
    """The AgentSession's stt / llm / tts for the configured VOICE_MODE.

    pipeline:    STT (Deepgram/Soniox) -> LLM via OpenRouter -> TTS (Sarvam/edge).
    gemini_live: one Gemini Live model hears the audio and speaks the answer itself. In tests
                 it heard Bangla with English number words exactly where Deepgram dropped
                 digits (eval/results/2026-10-29-voice-tuning.md). Current Live models only
                 answer in audio, so our TTS voice is not used in this mode.
    """
    mode = settings.voice_mode.lower()
    if mode == "pipeline":
        cfg = settings.llm_config()
        return {
            "stt": build_stt(settings),
            "llm": openai.LLM(
                model=cfg.model,
                api_key=cfg.api_key,
                base_url=cfg.base_url,
                temperature=cfg.temperature,
                extra_body=extra_body(cfg),
            ),
            "tts": build_tts(settings),
        }
    if mode == "gemini_live":
        if not settings.google_api_key:
            raise ProviderConfigError("VOICE_MODE=gemini_live needs GOOGLE_API_KEY")
        from google.genai import types

        voice = {"voice": settings.gemini_voice} if settings.gemini_voice else {}
        return {
            "llm": google.realtime.RealtimeModel(
                model=settings.gemini_live_model,
                api_key=settings.google_api_key,
                temperature=0.3,
                # Text of both sides, for transcripts and the audit trail.
                input_audio_transcription=types.AudioTranscriptionConfig(),
                output_audio_transcription=types.AudioTranscriptionConfig(),
                **voice,
            )
        }
    raise ProviderConfigError(
        f"unknown VOICE_MODE {settings.voice_mode!r} (pipeline | gemini_live)"
    )

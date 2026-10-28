"""Per-turn latency from LiveKit's chat-message metrics (PRD Section 11).

LiveKit stamps each finished message with timings. A customer message carries how long the
end-of-utterance decision and the transcript took; the agent message that answers it carries the
LLM first-token and TTS first-audio times. Voice-to-voice is the gap between the customer
stopping speaking and the agent's first audio, the number the PRD's success metric is about.
"""

from __future__ import annotations

from typing import Any


def _ms(seconds: Any) -> int | None:
    """Seconds -> whole milliseconds; None for missing or nonsensical (negative) values."""
    if not isinstance(seconds, int | float) or seconds < 0:
        return None
    return round(seconds * 1000)


def customer_latency(metrics: dict[str, Any] | None) -> dict[str, int]:
    m = metrics or {}
    found = {"eou_ms": _ms(m.get("end_of_turn_delay")), "stt_ms": _ms(m.get("transcription_delay"))}
    return {k: v for k, v in found.items() if v is not None}


def agent_latency(
    metrics: dict[str, Any] | None, customer_metrics: dict[str, Any] | None
) -> dict[str, int]:
    m = metrics or {}
    found = {
        "llm_ttft_ms": _ms(m.get("llm_node_ttft")),
        "tts_ttfb_ms": _ms(m.get("tts_node_ttfb")),
    }
    started = m.get("started_speaking_at")
    stopped = (customer_metrics or {}).get("stopped_speaking_at")
    if isinstance(started, int | float) and isinstance(stopped, int | float):
        found["v2v_ms"] = _ms(started - stopped)
    return {k: v for k, v in found.items() if v is not None}

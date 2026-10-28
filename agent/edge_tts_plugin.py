"""edge-tts as a LiveKit TTS plugin (dev voice, PRD Section 7).

LiveKit ships no edge-tts plugin, and edge-tts is an unofficial client of Microsoft's online
voices: it can break without notice. That is why TTS is chosen by config (TTS_PROVIDER) and
Sarvam is the demo voice. Audio arrives as MP3 chunks while the sentence is still being
synthesized, so the first audio is not delayed until the whole sentence is done.
"""

from __future__ import annotations

import edge_tts
from livekit.agents import APIConnectionError, APIConnectOptions, tts

SAMPLE_RATE = 24000  # edge-tts streams audio-24khz-48kbitrate-mono-mp3
NUM_CHANNELS = 1


class EdgeTTS(tts.TTS):
    def __init__(self, voice: str, rate: str = "+0%") -> None:
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False),
            sample_rate=SAMPLE_RATE,
            num_channels=NUM_CHANNELS,
        )
        self.voice = voice
        self.rate = rate

    @property
    def model(self) -> str:
        return "edge-tts"

    @property
    def provider(self) -> str:
        return "microsoft-edge"

    def synthesize(
        self, text: str, *, conn_options: APIConnectOptions | None = None
    ) -> tts.ChunkedStream:
        return _EdgeStream(
            tts=self, input_text=text, conn_options=conn_options or APIConnectOptions()
        )


class _EdgeStream(tts.ChunkedStream):
    def __init__(self, *, tts: EdgeTTS, input_text: str, conn_options: APIConnectOptions) -> None:
        super().__init__(tts=tts, input_text=input_text, conn_options=conn_options)
        self._edge = tts

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        communicate = edge_tts.Communicate(self._input_text, self._edge.voice, rate=self._edge.rate)
        output_emitter.initialize(
            request_id="edge-tts",
            sample_rate=SAMPLE_RATE,
            num_channels=NUM_CHANNELS,
            mime_type="audio/mpeg",
        )
        pushed = False
        try:
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    output_emitter.push(chunk["data"])
                    pushed = True
        except Exception as exc:  # edge-tts raises its own network errors
            raise APIConnectionError(f"edge-tts failed: {type(exc).__name__}") from exc
        if not pushed:
            raise APIConnectionError("edge-tts returned no audio")
        output_emitter.flush()

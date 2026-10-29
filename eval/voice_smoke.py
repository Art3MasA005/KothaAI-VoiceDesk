"""Automated voice smoke test: a synthetic customer calls the agent through LiveKit.

Joins a room via /voice/token, waits for the agent's greeting, speaks a Bangla sentence made
with edge-tts, and reports whether the agent answered and how long it took. It exercises the
whole pipeline (STT, LLM, tools, TTS) without a human, so a broken provider or config shows up in
minutes. The voice is synthetic and clean, so latency here is a floor, NOT the PRD's "10 clean
test calls" gate, which needs real human calls.

Needs the backend and the voice worker running.
Usage: uv run python eval/voice_smoke.py [--say "..."] [--url http://127.0.0.1:8010]
"""

from __future__ import annotations

import argparse
import asyncio
import io
import sys
import time

import av
import edge_tts
import httpx
import numpy as np
from livekit import rtc

RATE = 48000
FRAME = 480  # 10 ms
SPEECH_RMS = 500  # int16 RMS above this counts as audible speech
DEFAULT_SAY = "আমার অর্ডারটা কোথায় আছে একটু দেখবেন?"
VOICE = "bn-BD-PradeepNeural"


class SyntheticMic:
    """Streams audio like a real microphone: speech when asked, silence the rest of the time.
    Servers that detect end of speech from the audio itself (Gemini Live) need that silence.
    `noise_rms` adds steady background noise (a fan, a room) to every frame, as real mics do."""

    def __init__(self, source: rtc.AudioSource, noise_rms: float = 0.0) -> None:
        self.source = source
        self.noise_rms = noise_rms
        self.rng = np.random.default_rng(7)
        self.queue: asyncio.Queue[tuple[bytes, asyncio.Future]] = asyncio.Queue()
        self.task = asyncio.ensure_future(self._run())

    async def say(self, pcm: bytes) -> float:
        """Speak `pcm`; returns the time the last speech frame was sent."""
        done = asyncio.get_running_loop().create_future()
        await self.queue.put((pcm, done))
        return await done

    def _frame(self, chunk: bytes) -> rtc.AudioFrame:
        if self.noise_rms:
            samples = np.frombuffer(chunk, dtype=np.int16).astype(np.float64)
            samples += self.rng.normal(0.0, self.noise_rms, samples.size)
            chunk = np.clip(samples, -32768, 32767).astype(np.int16).tobytes()
        return rtc.AudioFrame(chunk, RATE, 1, FRAME)

    async def _run(self) -> None:
        silence = bytes(FRAME * 2)
        while True:
            if self.queue.empty():
                # paced in real time by the source
                await self.source.capture_frame(self._frame(silence))
                continue
            pcm, done = self.queue.get_nowait()
            for start in range(0, len(pcm) // 2, FRAME):
                chunk = pcm[start * 2 : (start + FRAME) * 2].ljust(FRAME * 2, b"\x00")
                await self.source.capture_frame(self._frame(chunk))
            done.set_result(time.perf_counter())

    def close(self) -> None:
        self.task.cancel()


def rms(frame: rtc.AudioFrame) -> float:
    samples = np.frombuffer(frame.data, dtype=np.int16).astype(np.float64)
    return float(np.sqrt(np.mean(samples**2))) if samples.size else 0.0


async def synthesize(text: str) -> bytes:
    """Edge-tts MP3 -> 48 kHz mono 16-bit PCM."""
    mp3 = b"".join(
        [
            c["data"]
            async for c in edge_tts.Communicate(text, VOICE).stream()
            if c["type"] == "audio"
        ]
    )
    pcm = bytearray()
    with av.open(io.BytesIO(mp3)) as container:
        resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)
        for frame in container.decode(audio=0):
            for out in resampler.resample(frame):
                pcm += out.to_ndarray().tobytes()
        for out in resampler.resample(None):
            pcm += out.to_ndarray().tobytes()
    return bytes(pcm)


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--say", default=DEFAULT_SAY)
    parser.add_argument("--url", default="http://127.0.0.1:8010")
    parser.add_argument("--wait", type=float, default=25.0, help="seconds to wait for a reply")
    args = parser.parse_args()

    async with httpx.AsyncClient(base_url=args.url, timeout=15) as http:
        r = await http.post("/voice/token")
    if r.status_code != 200:
        print(f"token endpoint failed: HTTP {r.status_code} {r.text[:120]}")
        return 1
    join = r.json()

    audio_at: list[float] = []  # times an audible agent frame arrived
    room = rtc.Room()

    async def consume(track: rtc.Track) -> None:
        async for event in rtc.AudioStream(track, sample_rate=RATE, num_channels=1):
            if rms(event.frame) > SPEECH_RMS:
                audio_at.append(time.perf_counter())

    @room.on("track_subscribed")
    def _on_track(track: rtc.Track, *_):
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            asyncio.ensure_future(consume(track))

    speech = await synthesize(args.say)
    await room.connect(join["url"], join["token"])
    source = rtc.AudioSource(RATE, 1)
    track = rtc.LocalAudioTrack.create_audio_track("mic", source)
    await room.local_participant.publish_track(
        track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
    )
    mic = SyntheticMic(source)
    print(f"joined {join['room']}; waiting for the greeting...")

    # The greeting starts when the agent joins; wait until it has been audible and then quiet.
    deadline = time.perf_counter() + 30
    while time.perf_counter() < deadline:
        await asyncio.sleep(0.25)
        if audio_at and time.perf_counter() - audio_at[-1] > 1.5:
            break
    else:
        print("FAIL: no greeting heard (is the voice worker running and registered?)")
        mic.close()
        await room.disconnect()
        return 1
    print(f"greeting heard ({len(audio_at)} audible frames); speaking: {args.say}")

    greeting_frames = len(audio_at)
    spoke_until = await mic.say(speech)

    deadline = time.perf_counter() + args.wait
    while time.perf_counter() < deadline and len(audio_at) == greeting_frames:  # noqa: ASYNC110
        await asyncio.sleep(0.05)
    answered = len(audio_at) > greeting_frames
    if answered:
        first = audio_at[greeting_frames]
        print(
            f"PASS: agent answered; first audio {max(0, first - spoke_until) * 1000:,.0f} ms "
            "after the end of speech (synthetic voice, local network)"
        )
        await asyncio.sleep(14)  # let the reply finish so its transcript is stored
    else:
        print("FAIL: the agent did not answer")
    mic.close()
    await room.disconnect()
    return 0 if answered else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

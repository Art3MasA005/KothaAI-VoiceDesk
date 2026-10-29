"""Automated barge-in and backchannel checks for F1, with a synthetic customer.

Barge-in:    while the agent is mid-answer, the customer speaks a real sentence. The reaction
             time is logged by the worker ("barge-in: agent stopped N ms after..."); the audio
             gap seen here is only indicative, since a pause between sentences looks the same.
Backchannel: while the agent is mid-answer, the customer says a one-word "জি" / "আচ্ছা". The
             agent should not be derailed: it may pause briefly but must carry on speaking.
Tool:        while the agent is mid-answer, the customer gives an order number and phone digits.
             The agent must verify and speak again; a silent agent here is the freeze seen in
             live calls (a tool result stuck behind a paused, never-finished speech).

The voice is synthetic and clean, so this is evidence, not a replacement for human test calls.
Needs the backend and the voice worker running.
Usage: uv run python eval/voice_bargein.py [--mode bargein|backchannel|both]
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time

import httpx
from livekit import rtc
from voice_smoke import RATE, SPEECH_RMS, SyntheticMic, rms, synthesize

QUESTION = "আপনি কী কী কাজে আমাকে সাহায্য করতে পারেন? একটু বিস্তারিত বলুন।"
INTERRUPTION = "থামুন, থামুন, আমি আমার অর্ডার নম্বরটা বলছি।"
BACKCHANNEL = "জি"
# Said in two parts with a pause, as callers do; the pause is what arms false-interruption.
ORDER = ("আমার অর্ডার নম্বর ডিবি ওয়ান জিরো টু ফোর ওয়ান।", "ফোনের শেষ চার সংখ্যা জিরো জিরো জিরো ওয়ান।")
ORDER_PAUSE = bytes(RATE * 2 * 6 // 5)  # 1.2 s of silence
GAP = 0.3  # silence longer than this ends a run of agent speech
REPLY_WAIT = 20.0  # seconds the agent gets to verify and answer after the customer stops


def runs(times: list[float]) -> list[tuple[float, float]]:
    """Group audible-frame times into (start, end) runs of continuous speech."""
    out: list[tuple[float, float]] = []
    for t in times:
        if out and t - out[-1][1] <= GAP:
            out[-1] = (out[-1][0], t)
        else:
            out.append((t, t))
    return out


async def scenario(url: str, interject: bytes, label: str, noise_rms: float = 0.0) -> dict:
    async with httpx.AsyncClient(base_url=url, timeout=15) as http:
        join = (await http.post("/voice/token")).json()
    audio_at: list[float] = []
    room = rtc.Room()

    async def consume(track: rtc.Track) -> None:
        async for event in rtc.AudioStream(track, sample_rate=RATE, num_channels=1):
            if rms(event.frame) > SPEECH_RMS:
                audio_at.append(time.perf_counter())

    @room.on("track_subscribed")
    def _on(track: rtc.Track, *_):
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            asyncio.ensure_future(consume(track))

    await room.connect(join["url"], join["token"])
    source = rtc.AudioSource(RATE, 1)
    mic = rtc.LocalAudioTrack.create_audio_track("mic", source)
    await room.local_participant.publish_track(
        mic, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
    )
    customer = SyntheticMic(source, noise_rms)

    async def quiet_for(seconds: float, limit: float) -> bool:
        end = time.perf_counter() + limit
        while time.perf_counter() < end:
            await asyncio.sleep(0.1)
            if audio_at and time.perf_counter() - audio_at[-1] > seconds:
                return True
        return False

    result = {"label": label, "ok": False, "note": ""}
    try:
        if not await quiet_for(1.5, 30):
            result["note"] = "no greeting heard (worker running?)"
            return result
        seen = len(audio_at)
        await customer.say(await synthesize(QUESTION))
        # Wait for the answer to start, then let it play for a moment so we interrupt mid-speech.
        end = time.perf_counter() + 25
        while len(audio_at) == seen and time.perf_counter() < end:  # noqa: ASYNC110
            await asyncio.sleep(0.05)
        if len(audio_at) == seen:
            result["note"] = "agent never answered the question"
            return result
        await asyncio.sleep(1.5)
        if time.perf_counter() - audio_at[-1] > 0.3:
            result["note"] = "answer ended before we could interrupt it (too short to test)"
            return result

        t_start = time.perf_counter()
        t_spoken = await customer.say(interject)
        if label.startswith("tool"):
            end = t_spoken + REPLY_WAIT
            while time.perf_counter() < end:  # noqa: ASYNC110
                if any(t > t_spoken + 0.5 for t in audio_at):
                    break
                await asyncio.sleep(0.1)
            replies = [t for t in audio_at if t > t_spoken + 0.5]
            result.update(ok=True, reply_ms=(replies[0] - t_spoken) * 1000 if replies else None)
            return result
        await asyncio.sleep(6)  # let the agent react and (if backchannel) resume

        after = [t for t in audio_at if t >= t_start - 0.05]
        agent_runs = runs(after)
        first_stop = agent_runs[0][1] if agent_runs else t_start
        result.update(
            ok=True,
            stop_ms=max(0.0, (first_stop - t_start) * 1000),
            resumed=len(agent_runs) > 1,
            runs=len(agent_runs),
            pause_ms=((agent_runs[1][0] - agent_runs[0][1]) * 1000)
            if len(agent_runs) > 1
            else None,
        )
        return result
    finally:
        customer.close()
        await room.disconnect()


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mode", default="both", choices=["bargein", "backchannel", "tool", "both", "all"]
    )
    parser.add_argument("--url", default="http://127.0.0.1:8010")
    parser.add_argument("--reps", type=int, default=2)
    parser.add_argument(
        "--noise", type=float, default=0.0, help="background noise RMS (int16), e.g. 300"
    )
    args = parser.parse_args()

    interruption = await synthesize(INTERRUPTION)
    backchannel = await synthesize(BACKCHANNEL)
    order = await synthesize(ORDER[0]) + ORDER_PAUSE + await synthesize(ORDER[1])
    failed = 0
    for mode, pcm in (("bargein", interruption), ("backchannel", backchannel), ("tool", order)):
        wanted = {"all": True, "both": mode != "tool"}.get(args.mode, args.mode == mode)
        if not wanted:
            continue
        for rep in range(args.reps):
            r = await scenario(args.url, pcm, f"{mode} #{rep + 1}", args.noise)
            if not r["ok"]:
                print(f"{r['label']}: could not test: {r['note']}")
                failed += 1
            elif mode == "tool":
                if r["reply_ms"] is None:
                    print(f"{r['label']}: FROZE, no agent speech within {REPLY_WAIT:.0f} s")
                    failed += 1
                else:
                    print(f"{r['label']}: agent answered {r['reply_ms']:.0f} ms after the customer")
            elif mode == "bargein":
                print(
                    f"{r['label']}: agent audio stopped {r['stop_ms']:.0f} ms after the customer "
                    "started speaking (target <= 300 ms)"
                )
            else:
                verdict = (
                    f"resumed after a {r['pause_ms']:.0f} ms pause"
                    if r["resumed"]
                    else "did NOT resume: the backchannel derailed the answer"
                )
                print(f"{r['label']}: agent audio {verdict}; stopped {r['stop_ms']:.0f} ms in")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

"""Compare Soniox and Deepgram on your 30 recorded clips (PRD M2 gate: pick the STT provider).

Each clip is streamed through the same LiveKit plugin the voice worker uses, paced in real time,
so the numbers reflect production behaviour. Reports word and character error rates, whether the
order ids and digits came through exactly (the metric that matters: a wrong digit fails a
verification), and the delay from the end of speech to the final transcript.

Usage: uv run python eval/stt_benchmark.py [--providers soniox,deepgram] [--fast]
Clips: eval/stt_clips/NN.wav (or m4a/mp3/...), sentences in eval/stt_clips/script.yaml.
Writes eval/results/<date>-stt-benchmark.md. Uses free-tier credit: ~3 minutes of audio each.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import statistics
import sys
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

CLIPS = Path(__file__).with_name("stt_clips")
RESULTS = Path(__file__).with_name("results")
AUDIO_SUFFIXES = (".wav", ".m4a", ".mp3", ".ogg", ".flac", ".webm", ".aac", ".opus")

_BN_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
_DIGIT_WORDS = {
    "শূন্য": "0", "এক": "1", "দুই": "2", "তিন": "3", "চার": "4", "পাঁচ": "5", "ছয়": "6",
    "সাত": "7", "আট": "8", "নয়": "9",
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
    "seven": "7", "eight": "8", "nine": "9",
}  # fmt: skip


# --- scoring (pure, unit-tested) ------------------------------------------------------------


def normalize(text: str) -> str:
    """Lowercase, Bangla digits to ASCII, punctuation removed; so only wording is compared."""
    text = text.translate(_BN_DIGITS).lower()
    # Drop punctuation and symbols only. A regex like [^\w\s] would also strip Bangla vowel signs
    # and the hasanta (Unicode marks), turning every word into fragments.
    text = "".join(" " if unicodedata.category(c)[0] in "PS" else c for c in text)
    return re.sub(r"\s+", " ", text).strip()


def edit_distance(a: list, b: list) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def word_errors(ref: str, hyp: str) -> tuple[int, int]:
    r, h = normalize(ref).split(), normalize(hyp).split()
    return edit_distance(r, h), len(r)


def char_errors(ref: str, hyp: str) -> tuple[int, int]:
    r, h = list(normalize(ref).replace(" ", "")), list(normalize(hyp).replace(" ", ""))
    return edit_distance(r, h), len(r)


def digit_stream(text: str) -> str:
    """Every digit in order, whether written as numerals or spoken as words ('এক শূন্য' -> 10)."""
    out = []
    for token in normalize(text).split():
        if token in _DIGIT_WORDS:
            out.append(_DIGIT_WORDS[token])
        else:
            out.append("".join(c for c in token if c.isdigit()))
    return "".join(out)


def entities_correct(entities: list[str], hyp: str) -> tuple[int, int]:
    """(entities found exactly, entities expected). Each must appear as an unbroken digit run."""
    digits = digit_stream(hyp)
    return sum(e in digits for e in entities), len(entities)


# --- audio and running ----------------------------------------------------------------------


def find_clip(clip_id: str) -> Path | None:
    for suffix in AUDIO_SUFFIXES:
        path = CLIPS / f"{clip_id}{suffix}"
        if path.exists():
            return path
    return None


def load_pcm16k(path: Path) -> bytes:
    """Decode any audio file to 16 kHz mono 16-bit PCM."""
    import av

    pcm = bytearray()
    with av.open(str(path)) as container:
        resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
        for frame in container.decode(audio=0):
            for out in resampler.resample(frame):
                pcm += out.to_ndarray().tobytes()
        for out in resampler.resample(None):
            pcm += out.to_ndarray().tobytes()
    return bytes(pcm)


@dataclass
class Result:
    provider: str
    clip_id: str
    kind: str
    reference: str
    hypothesis: str = ""
    delay_ms: float | None = None
    error: str = ""
    word_err: tuple[int, int] = (0, 0)
    char_err: tuple[int, int] = (0, 0)
    entities: tuple[int, int] = (0, 0)
    notes: list[str] = field(default_factory=list)


async def transcribe(stt_impl, pcm: bytes, realtime: bool) -> tuple[str, float]:
    """Stream `pcm` and return (final text, ms from the end of speech to the last final)."""
    from livekit import rtc
    from livekit.agents import stt

    stream = stt_impl.stream()
    chunk = 1600  # 50 ms of 16 kHz samples
    finals: list[str] = []
    last_final = time.perf_counter()
    end_of_speech = [0.0]

    async def push() -> None:
        for start in range(0, len(pcm) // 2, chunk):
            samples = pcm[start * 2 : (start + chunk) * 2]
            frame = rtc.AudioFrame(
                data=samples,
                sample_rate=16000,
                num_channels=1,
                samples_per_channel=len(samples) // 2,
            )
            stream.push_frame(frame)
            if realtime:
                await asyncio.sleep(0.05)
        # Half a second of silence so the provider's endpointing sees speech stop.
        silence = bytes(chunk * 2)
        for _ in range(10):
            stream.push_frame(
                rtc.AudioFrame(
                    data=silence, sample_rate=16000, num_channels=1, samples_per_channel=chunk
                )
            )
            if realtime:
                await asyncio.sleep(0.05)
        end_of_speech[0] = time.perf_counter() - (0.5 if realtime else 0)
        stream.end_input()

    pusher = asyncio.ensure_future(push())
    try:
        async with asyncio.timeout(60):
            async for event in stream:
                if event.type == stt.SpeechEventType.FINAL_TRANSCRIPT and event.alternatives:
                    text = event.alternatives[0].text.strip()
                    if text:
                        finals.append(text)
                        last_final = time.perf_counter()
    finally:
        pusher.cancel()
        await stream.aclose()
    return " ".join(finals), max(0.0, (last_final - end_of_speech[0]) * 1000)


async def run_provider(provider: str, clips: list[dict], realtime: bool) -> list[Result]:
    import aiohttp

    from agent.config import AgentSettings
    from agent.providers import build_stt

    settings = AgentSettings()
    results: list[Result] = []
    async with aiohttp.ClientSession() as http:
        impl = build_stt(settings, http_session=http, provider=provider)
        for clip in clips:
            res = Result(provider, clip["id"], clip["kind"], clip["say"])
            try:
                res.hypothesis, res.delay_ms = await transcribe(
                    impl, load_pcm16k(clip["path"]), realtime
                )
                res.word_err = word_errors(clip["say"], res.hypothesis)
                res.char_err = char_errors(clip["say"], res.hypothesis)
                res.entities = entities_correct(clip.get("entities", []), res.hypothesis)
            except Exception as exc:  # one bad clip must not abort the run
                res.error = f"{type(exc).__name__}: {str(exc)[:120]}"
            results.append(res)
            print(f"{provider:9s} clip {clip['id']} {'ERR ' + res.error if res.error else 'ok'}")
    return results


# --- report ---------------------------------------------------------------------------------


def _rate(pairs: list[tuple[int, int]]) -> str:
    total = sum(p[1] for p in pairs)
    return f"{100 * sum(p[0] for p in pairs) / total:.1f}%" if total else "–"


def report(results: list[Result], n_clips: int, realtime: bool) -> str:
    providers = sorted({r.provider for r in results})
    lines = [
        f"# STT benchmark, {date.today().isoformat()}",
        "",
        f"{n_clips} clips recorded by the project owner; audio streamed through the same LiveKit "
        f"plugins the voice worker uses ({'real-time pacing' if realtime else 'fast, not paced'}). "
        "Lower error rates are better. *Digits exact* counts order ids and last-4 numbers that "
        "came back as an unbroken correct digit run (numerals or spoken words): a wrong digit "
        "fails verification. Delay = end of speech to final transcript.",
        "",
        "| Provider | Clips ok | WER | CER | Digits exact | Delay median | Delay p90 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for p in providers:
        mine = [r for r in results if r.provider == p]
        ok = [r for r in mine if not r.error]
        delays = sorted(r.delay_ms for r in ok if r.delay_ms is not None)
        ent = [r.entities for r in ok if r.entities[1]]
        lines.append(
            f"| {p} | {len(ok)}/{len(mine)} | {_rate([r.word_err for r in ok])} "
            f"| {_rate([r.char_err for r in ok])} "
            f"| {sum(e[0] for e in ent)}/{sum(e[1] for e in ent)} "
            f"| {statistics.median(delays):,.0f} ms "
            f"| {delays[round(0.9 * (len(delays) - 1))]:,.0f} ms |"
            if delays
            else f"| {p} | {len(ok)}/{len(mine)} | – | – | – | – | – |"
        )
    lines += ["", "## By kind (WER)", "", "| Kind | " + " | ".join(providers) + " |"]
    lines.append("| --- |" + " --- |" * len(providers))
    for kind in sorted({r.kind for r in results}):
        cells = [
            _rate(
                [r.word_err for r in results if r.provider == p and r.kind == kind and not r.error]
            )
            for p in providers
        ]
        lines.append(f"| {kind} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "## Per clip",
        "",
        "| Clip | Provider | Said | Heard | Entities | Delay |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in sorted(results, key=lambda r: (r.clip_id, r.provider)):
        heard = (r.error or r.hypothesis).replace("|", "\\|")
        ent = f"{r.entities[0]}/{r.entities[1]}" if r.entities[1] else "–"
        delay = f"{r.delay_ms:,.0f} ms" if r.delay_ms is not None else "–"
        said = r.reference.replace("|", "\|")
        lines.append(f"| {r.clip_id} | {r.provider} | {said} | {heard} | {ent} | {delay} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--providers", default="soniox,deepgram")
    parser.add_argument(
        "--fast", action="store_true", help="push audio unpaced (quicker, less realistic)"
    )
    args = parser.parse_args()

    script = yaml.safe_load((CLIPS / "script.yaml").read_text(encoding="utf-8"))
    clips = []
    for item in script:
        path = find_clip(item["id"])
        if path:
            clips.append({**item, "path": path})
    missing = [i["id"] for i in script if find_clip(i["id"]) is None]
    if not clips:
        print(
            f"No clips found in {CLIPS}. Record the sentences in script.yaml first.",
            file=sys.stderr,
        )
        return 1
    if missing:
        print(
            f"note: {len(missing)} clips missing ({', '.join(missing)}); benchmarking {len(clips)}"
        )

    realtime = not args.fast
    results: list[Result] = []
    for provider in args.providers.split(","):
        results += asyncio.run(run_provider(provider, clips, realtime))
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"{date.today().isoformat()}-stt-benchmark.md"
    out.write_text(report(results, len(clips), realtime), encoding="utf-8")
    print(f"\nwrote {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

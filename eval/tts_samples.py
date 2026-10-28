"""Make a listening page: the same Bangla sentences in many TTS voices, to choose by ear.

Naturalness is a human judgement, so this produces audio instead of a score. Output goes to
eval/tts_samples/ (git-ignored) with an index.html of audio players. Uses a few Sarvam calls
(free-trial credit); edge-tts needs no key.

Usage: uv run python eval/tts_samples.py [--sarvam-v3 shubh,ritu,...] [--sarvam-v2 anushka,...]
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import html
import os
import sys
from pathlib import Path

import edge_tts
import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).with_name("tts_samples")

SENTENCES = {
    "A": "আসসালামু আলাইকুম, আমি দেশি বাজারের এআই সহকারী। কীভাবে সাহায্য করতে পারি?",
    "B": "জি, আপনার অর্ডারটা এখন কুরিয়ারের কাছে আছে। আজকেই পৌঁছে যাবে, চিন্তা করবেন না।",
}
SARVAM_V3 = "shubh,ritu,priya,kavya,aditya,rahul,kabir,advait"
SARVAM_V2 = "anushka,manisha,vidya,abhilash,karun"
EDGE = "bn-BD-NabanitaNeural,bn-BD-PradeepNeural"
SARVAM_URL = "https://api.sarvam.ai/text-to-speech"


async def sarvam(client: httpx.AsyncClient, key: str, model: str, speaker: str, text: str) -> bytes:
    body = {
        "text": text,
        "target_language_code": "bn-IN",
        "speaker": speaker,
        "model": model,
        "speech_sample_rate": 24000,
    }
    r = await client.post(SARVAM_URL, json=body, headers={"api-subscription-key": key})
    r.raise_for_status()
    return base64.b64decode(r.json()["audios"][0])


async def edge(voice: str, text: str) -> bytes:
    stream = edge_tts.Communicate(text, voice).stream()
    return b"".join([c["data"] async for c in stream if c["type"] == "audio"])


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sarvam-v3", default=SARVAM_V3)
    parser.add_argument("--sarvam-v2", default=SARVAM_V2)
    parser.add_argument("--edge", default=EDGE)
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    key = os.environ.get("SARVAM_API_KEY", "")
    OUT.mkdir(exist_ok=True)

    jobs: list[tuple[str, str, str, str]] = []  # label, group, file suffix, kind/voice
    for voice in filter(None, args.edge.split(",")):
        jobs.append((f"edge-tts {voice}", "edge", voice, "edge"))
    if key:
        for voice in filter(None, args.sarvam_v3.split(",")):
            jobs.append((f"Sarvam v3 {voice}", "sarvam-v3", voice, "bulbul:v3"))
        for voice in filter(None, args.sarvam_v2.split(",")):
            jobs.append((f"Sarvam v2 {voice}", "sarvam-v2", voice, "bulbul:v2"))
    else:
        print("SARVAM_API_KEY not set: only edge-tts voices will be made", file=sys.stderr)

    rows = []
    async with httpx.AsyncClient(timeout=60) as client:
        for label, group, voice, kind in jobs:
            players = []
            for sid, text in SENTENCES.items():
                ext = "mp3" if kind == "edge" else "wav"
                name = f"{group}-{voice}-{sid}.{ext}".replace(":", "-")
                try:
                    data = await (
                        edge(voice, text)
                        if kind == "edge"
                        else sarvam(client, key, kind, voice, text)
                    )
                    (OUT / name).write_bytes(data)
                    players.append(
                        f'<audio controls preload="none" src="{html.escape(name)}"></audio>'
                    )
                except Exception as exc:  # one bad voice must not stop the page
                    players.append(f"<em>failed: {type(exc).__name__}</em>")
            print("made", label)
            rows.append(
                f"<tr><td>{html.escape(label)}</td><td>{'</td><td>'.join(players)}</td></tr>"
            )

    head = "".join(f"<th>{sid}: {html.escape(t[:34])}...</th>" for sid, t in SENTENCES.items())
    (OUT / "index.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>TTS voices</title>'
        "<style>body{font-family:system-ui;margin:2rem}td,th{padding:.4rem .8rem;text-align:left}"
        "tr:nth-child(even){background:#f3f3f3}</style>"
        f"<h1>Bangla TTS voices</h1><table><tr><th>Voice</th>{head}</tr>{''.join(rows)}</table>",
        encoding="utf-8",
    )
    print(f"\nOpen: {OUT / 'index.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

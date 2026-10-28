"""Voice latency from stored calls: the numbers behind the PRD's headline metric.

Reads the per-turn latency the voice worker saved to `transcripts` and reports median and p90 for
each stage and for voice-to-voice (customer stops speaking -> first agent audio).
PRD target: median voice-to-voice < 1,500 ms (stretch < 1,200 ms).

Usage: uv run python eval/voice_latency_report.py [--days 7] [--write]
  --write saves eval/results/<date>-voice-latency.md
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
from datetime import date
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
RESULTS = Path(__file__).with_name("results")

STAGES = [
    ("eou_ms", "End of utterance", "customer turn"),
    ("stt_ms", "STT final transcript", "customer turn"),
    ("llm_ttft_ms", "LLM first token", "agent turn"),
    ("tts_ttfb_ms", "TTS first audio", "agent turn"),
    ("v2v_ms", "Voice-to-voice", "agent turn"),
]
TARGET_MS, STRETCH_MS = 1500, 1200


def percentile(values: list[int], q: float) -> int:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))]


def summarize(rows: list[dict]) -> dict[str, dict[str, int]]:
    """Per stage: n, median, p90 over the rows where that stage was recorded."""
    out = {}
    for column, _label, _where in STAGES:
        values = [r[column] for r in rows if r.get(column) is not None]
        if values:
            out[column] = {
                "n": len(values),
                "median": round(statistics.median(values)),
                "p90": percentile(values, 0.9),
            }
    return out


def verdict(summary: dict[str, dict[str, int]]) -> str:
    v2v = summary.get("v2v_ms")
    if not v2v:
        return "No voice-to-voice data yet."
    median = v2v["median"]
    if median < STRETCH_MS:
        return f"Median {median} ms: meets the stretch target (< {STRETCH_MS} ms)."
    if median < TARGET_MS:
        return f"Median {median} ms: meets the target (< {TARGET_MS} ms)."
    return f"Median {median} ms: **misses** the target (< {TARGET_MS} ms)."


def render(summary: dict[str, dict[str, int]], days: int, calls: int) -> str:
    lines = [
        f"# Voice latency, {date.today().isoformat()}",
        "",
        f"Last {days} days, {calls} voice calls. Stored per turn by the voice worker.",
        "",
        "| Stage | Turns | Median | p90 |",
        "| --- | --- | --- | --- |",
    ]
    for column, label, _where in STAGES:
        s = summary.get(column)
        if s:
            lines.append(f"| {label} | {s['n']} | {s['median']:,} ms | {s['p90']:,} ms |")
    return "\n".join(lines + ["", verdict(summary), ""])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("DATABASE_URL is not set", file=sys.stderr)
        return 1
    try:
        conn = psycopg.connect(url)
    except psycopg.Error as exc:  # the message can quote the connection string; never print it
        print(f"could not connect: {type(exc).__name__}", file=sys.stderr)
        return 1
    with conn:
        cur = conn.execute(
            "select t.eou_ms, t.stt_ms, t.llm_ttft_ms, t.tts_ttfb_ms, t.v2v_ms, t.session_id "
            "from transcripts t join call_sessions s on s.id = t.session_id "
            "where s.channel = 'voice' and t.created_at > now() - make_interval(days => %s)",
            (args.days,),
        )
        names = [d.name for d in cur.description]
        rows = [dict(zip(names, r, strict=True)) for r in cur.fetchall()]
    summary = summarize(rows)
    text = render(summary, args.days, len({r["session_id"] for r in rows}))
    print(text)
    if args.write:
        RESULTS.mkdir(exist_ok=True)
        out = RESULTS / f"{date.today().isoformat()}-voice-latency.md"
        out.write_text(text, encoding="utf-8")
        print(f"wrote {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

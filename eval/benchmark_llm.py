"""Benchmark OpenRouter models on Bangla customer messages (PRD M1 gate).

Measures, per model and reasoning setting: first-token latency (first streamed text or tool-call
chunk), total latency, whether the tool choice was allowed, reply language and length, and cost.
Spends OpenRouter credit (a few cents). Writes eval/results/<date>-llm-benchmark.md.

Usage: uv run python eval/benchmark_llm.py [--models a,b,c] [--reps 2] [--reasoning default,off]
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
from openai import AsyncOpenAI  # noqa: E402

from agent.config import AgentSettings  # noqa: E402
from agent_core.brain import Conversation  # noqa: E402
from agent_core.llm import LLMConfig, request_kwargs  # noqa: E402
from agent_core.tools import TOOL_SPECS  # noqa: E402

DEFAULT_MODELS = [
    "anthropic/claude-haiku-5.5",
    "openai/gpt-6-luna",
    "google/gemini-3.1-flash-lite",
    "qwen/qwen3.7-flash",  # requested: much cheaper, check it holds up in Bangla
]
PROMPTS = Path(__file__).with_name("benchmark_prompts.yaml")
RESULTS = Path(__file__).with_name("results")

_BANGLA = re.compile(r"[\u0980-\u09FF]")


# --- checks (pure, unit-tested) -------------------------------------------------------------


def bangla_ratio(text: str) -> float:
    # Count letters by Unicode category: Bangla vowel signs are marks, which \w would skip.
    letters = [c for c in text if unicodedata.category(c).startswith("L")]
    return sum(bool(_BANGLA.match(c)) for c in letters) / len(letters) if letters else 0.0


def language_ok(text: str, lang: str) -> bool:
    """Bangla and Banglish messages get Bangla-script replies; English gets English."""
    ratio = bangla_ratio(text)
    return ratio >= 0.5 if lang in ("bn", "banglish") else ratio <= 0.1


def sentence_count(text: str) -> int:
    return len([s for s in re.split(r"[।.!?]+", text) if s.strip()])


def tool_ok(called: list[str], expect: list[str], forbid: list[str]) -> bool:
    if any(name in forbid for name in called):
        return False
    if not called:
        return "none" in expect
    return all(name in expect for name in called)


# --- running --------------------------------------------------------------------------------


@dataclass
class Sample:
    model: str
    reasoning: str
    prompt_id: str
    ttft_ms: float | None = None
    total_ms: float | None = None
    text: str = ""
    tools: list[str] = field(default_factory=list)
    cost: float = 0.0
    error: str = ""
    tool_ok: bool = False
    lang_ok: bool | None = None
    short_ok: bool | None = None


async def run_one(client: AsyncOpenAI, config: LLMConfig, prompt: dict) -> Sample:
    sample = Sample(config.model, config.reasoning or "default", prompt["id"])
    convo = Conversation(state_note=prompt.get("state"))
    convo.add_customer(prompt["text"])
    kwargs = request_kwargs(config, convo.for_llm(), TOOL_SPECS)
    kwargs["extra_body"]["usage"] = {"include": True}  # OpenRouter reports the cost
    names: dict[int, str] = {}
    parts: list[str] = []
    started = time.perf_counter()
    try:
        stream = await client.chat.completions.create(**kwargs)
        async for chunk in stream:
            usage = getattr(chunk, "usage", None)
            if usage is not None:
                sample.cost = float((usage.model_extra or {}).get("cost") or 0)
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if (delta.content or delta.tool_calls) and sample.ttft_ms is None:
                sample.ttft_ms = (time.perf_counter() - started) * 1000
            if delta.content:
                parts.append(delta.content)
            for tc in delta.tool_calls or []:
                if tc.function and tc.function.name:
                    names[tc.index] = names.get(tc.index, "") + tc.function.name
    except Exception as exc:  # recorded, not fatal: one failing model must not stop the run
        sample.error = f"{type(exc).__name__}: {str(exc)[:160]}"
        return sample
    sample.total_ms = (time.perf_counter() - started) * 1000
    sample.text = "".join(parts).strip()
    sample.tools = [names[i] for i in sorted(names)]
    sample.tool_ok = tool_ok(sample.tools, prompt["expect"], prompt.get("forbid", []))
    if sample.text:
        sample.lang_ok = language_ok(sample.text, prompt["lang"])
        sample.short_ok = sentence_count(sample.text) <= 2
    return sample


async def run(models: list[str], reasonings: list[str], reps: int) -> list[Sample]:
    settings = AgentSettings()
    if not (settings.openrouter_api_key and settings.openrouter_base_url):
        raise SystemExit("Set OPENROUTER_API_KEY and OPENROUTER_BASE_URL in .env")
    prompts = yaml.safe_load(PROMPTS.read_text(encoding="utf-8"))
    client = AsyncOpenAI(
        base_url=settings.openrouter_base_url, api_key=settings.openrouter_api_key, timeout=60
    )
    configs = [
        LLMConfig(
            settings.openrouter_base_url,
            settings.openrouter_api_key,
            m,
            reasoning="" if r == "default" else r,
        )
        for m in models
        for r in reasonings
    ]
    for config in configs:  # warm-up, not counted: the first request often hits a cold route
        await run_one(client, config, prompts[0])
    samples: list[Sample] = []
    # Interleave configs per prompt so network drift hits every model alike.
    for rep in range(reps):
        for prompt in prompts:
            for config in configs:
                s = await run_one(client, config, prompt)
                samples.append(s)
                mark = "ERR" if s.error else ("ok " if s.tool_ok else "BAD")
                print(
                    f"rep{rep + 1} {prompt['id']:22s} {config.model:32s} "
                    f"{s.reasoning:7s} {mark} ttft={s.ttft_ms or 0:6.0f}ms"
                )
    return samples


# --- report ---------------------------------------------------------------------------------


def _pct(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))]


def report(samples: list[Sample], reps: int) -> str:
    groups: dict[tuple[str, str], list[Sample]] = {}
    for s in samples:
        groups.setdefault((s.model, s.reasoning), []).append(s)
    lines = [
        f"# LLM benchmark, {date.today().isoformat()}",
        "",
        f"10 prompts × {reps} reps per model and reasoning setting; one LLM call each, tools "
        "offered but not run. TTFT = first streamed text or tool-call chunk, measured from this "
        "machine (network included). Prompt version and cases: `eval/benchmark_prompts.yaml`.",
        "",
        "| Model | Reasoning | Errors | TTFT median | TTFT p90 | Total median | Tool choice ok "
        "| Language ok | ≤2 sentences | Cost |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for (model, reasoning), group in groups.items():
        good = [s for s in group if not s.error]
        ttft = [s.ttft_ms for s in good if s.ttft_ms is not None]
        total = [s.total_ms for s in good if s.total_ms is not None]
        texts = [s for s in good if s.lang_ok is not None]
        fmt = (lambda v: f"{v:,.0f} ms") if ttft else (lambda v: "–")
        lines.append(
            f"| `{model}` | {reasoning} | {len(group) - len(good)}/{len(group)} "
            f"| {fmt(statistics.median(ttft)) if ttft else '–'} "
            f"| {fmt(_pct(ttft, 0.9)) if ttft else '–'} "
            f"| {fmt(statistics.median(total)) if total else '–'} "
            f"| {sum(s.tool_ok for s in good)}/{len(group)} "
            f"| {sum(bool(s.lang_ok) for s in texts)}/{len(texts)} "
            f"| {sum(bool(s.short_ok) for s in texts)}/{len(texts)} "
            f"| ${sum(s.cost for s in group):.4f} |"
        )
    errors = [s for s in samples if s.error]
    if errors:
        lines += ["", "## Errors", ""]
        seen = set()
        for s in errors:
            key = (s.model, s.reasoning, s.error)
            if key not in seen:
                seen.add(key)
                lines.append(f"- `{s.model}` ({s.reasoning}): {s.error}")
    lines += [
        "",
        "## Replies (rep 1), for a human quality score",
        "",
        "| Prompt | Model | Reasoning | Tools | Reply | Score 1–5 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for s in samples[: len(samples) // reps]:
        reply = (s.error or s.text or "").replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {s.prompt_id} | `{s.model}` | {s.reasoning} | {', '.join(s.tools) or '–'} "
            f"| {reply} |  |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", default=",".join(DEFAULT_MODELS))
    parser.add_argument("--reasoning", default="default,off")
    parser.add_argument("--reps", type=int, default=2)
    args = parser.parse_args()
    samples = asyncio.run(run(args.models.split(","), args.reasoning.split(","), args.reps))
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"{date.today().isoformat()}-llm-benchmark.md"
    out.write_text(report(samples, args.reps), encoding="utf-8")
    print(f"\nwrote {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

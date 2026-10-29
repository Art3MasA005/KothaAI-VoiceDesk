"""Compare embedding models on the KB and choose the confidence threshold (PRD F3).

For each model: embed the 7 policy documents (same text as the seed) and the questions in
kb_questions.yaml, rank documents by cosine similarity, and report top-1 accuracy on the 15
in-scope questions. The threshold is placed midway between the lowest correct in-scope score and
the highest out-of-scope score; the gap between them is the safety margin (bigger is better).
Costs a fraction of a cent. Writes eval/results/<date>-kb-eval.md.

Usage: uv run python eval/kb_eval.py [--models a,b,c]
"""

from __future__ import annotations

import argparse
import asyncio
import math
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "supabase" / "seed"))

import yaml  # noqa: E402
from seed_data import KB_DOCUMENTS  # noqa: E402

from backend.app.config import Settings  # noqa: E402
from backend.app.services.kb import OpenRouterEmbedder  # noqa: E402

DEFAULT_MODELS = "qwen/qwen3-embedding-8b,google/gemini-embedding-001,openai/text-embedding-3-small"
QUESTIONS = Path(__file__).with_name("kb_questions.yaml")
RESULTS = Path(__file__).with_name("results")


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def evaluate(doc_vecs, doc_titles, questions, q_vecs) -> dict:
    """Pure scoring: accuracy, scores, and the threshold that separates in/out of scope."""
    rows, correct_scores, oos_scores = [], [], []
    for q, qv in zip(questions, q_vecs, strict=True):
        scored = sorted(
            ((cosine(qv, dv), t) for dv, t in zip(doc_vecs, doc_titles, strict=True)), reverse=True
        )
        top_score, top_title = scored[0]
        ok = q["doc"] is None or top_title == q["doc"]
        rows.append(
            {"q": q["q"], "expected": q["doc"], "got": top_title, "score": top_score, "ok": ok}
        )
        if q["doc"] is None:
            oos_scores.append(top_score)
        elif ok:
            correct_scores.append(top_score)
    in_scope = [r for r in rows if r["expected"] is not None]
    low_in = min(correct_scores) if correct_scores else 0.0
    high_out = max(oos_scores) if oos_scores else 0.0
    return {
        "accuracy": sum(r["ok"] for r in in_scope) / len(in_scope),
        "correct": sum(r["ok"] for r in in_scope),
        "n_in": len(in_scope),
        "lowest_in_scope": low_in,
        "highest_out_of_scope": high_out,
        "margin": low_in - high_out,
        "threshold": (low_in + high_out) / 2,
        "rows": rows,
    }


async def run(models: list[str]) -> dict[str, dict]:
    settings = Settings()
    questions = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))
    titles = [t for t, _ in KB_DOCUMENTS]
    doc_texts = [f"{t}\n{c}" for t, c in KB_DOCUMENTS]  # same text embed_documents uses
    results = {}
    for model in models:
        embedder = OpenRouterEmbedder(
            settings.openrouter_base_url, settings.openrouter_api_key, model
        )
        try:
            doc_vecs = await embedder.embed(doc_texts)
            q_vecs = await embedder.embed([q["q"] for q in questions])
        except Exception as exc:
            results[model] = {"error": f"{type(exc).__name__}: {str(exc)[:120]}"}
            continue
        results[model] = evaluate(doc_vecs, titles, questions, q_vecs)
        r = results[model]
        print(
            f"{model:36s} top-1 {r['correct']}/{r['n_in']}  margin {r['margin']:+.3f}  "
            f"threshold {r['threshold']:.3f}"
        )
    return results


def report(results: dict[str, dict]) -> str:
    lines = [
        f"# Knowledge-base eval, {date.today().isoformat()}",
        "",
        "15 in-scope policy questions (Bangla, Banglish, English) and 5 out-of-scope ones against "
        "the 7 seeded documents. *Margin* = lowest score of a correctly answered in-scope question "
        "minus the highest out-of-scope score: positive means one threshold separates them all.",
        "",
        "| Model | Top-1 correct | Lowest in-scope | Highest out-of-scope | Margin | Threshold |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for model, r in results.items():
        if "error" in r:
            lines.append(f"| `{model}` | error: {r['error']} | | | | |")
            continue
        lines.append(
            f"| `{model}` | {r['correct']}/{r['n_in']} | {r['lowest_in_scope']:.3f} "
            f"| {r['highest_out_of_scope']:.3f} | {r['margin']:+.3f} | {r['threshold']:.3f} |"
        )
    for model, r in results.items():
        if "error" in r:
            continue
        lines += [
            "",
            f"## `{model}`",
            "",
            "| Question | Expected | Top document | Score |",
            "| --- | --- | --- | --- |",
        ]
        for row in r["rows"]:
            mark = "" if row["ok"] else " ❌"
            lines.append(
                f"| {row['q']} | {row['expected'] or '(out of scope)'} | {row['got']}{mark} "
                f"| {row['score']:.3f} |"
            )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", default=DEFAULT_MODELS)
    args = parser.parse_args()
    results = asyncio.run(run(args.models.split(",")))
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"{date.today().isoformat()}-kb-eval.md"
    out.write_text(report(results), encoding="utf-8")
    print(f"\nwrote {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

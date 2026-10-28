"""The benchmark's automatic checks (no network)."""

from pathlib import Path

import yaml
from benchmark_llm import language_ok, sentence_count, tool_ok

from agent_core.tools import TOOL_NAMES


def test_language_check():
    assert language_ok("জি, আপনার অর্ডার নম্বরটা বলবেন?", "bn")
    assert language_ok("জি, DB-10234 অর্ডারটা দেখছি।", "banglish")
    assert not language_ok("Sure, what's your order number?", "bn")
    assert language_ok("Sure, what's your order number?", "en")
    assert not language_ok("জি, বলুন।", "en")


def test_sentence_count_handles_bangla_dari():
    assert sentence_count("জি। আপনার অর্ডার নম্বর বলবেন?") == 2
    assert sentence_count("Sure. One. Two.") == 3
    assert sentence_count("") == 0


def test_tool_check():
    assert tool_ok([], ["none"], [])
    assert not tool_ok([], ["verify_caller"], [])
    assert tool_ok(["verify_caller"], ["verify_caller"], [])
    assert not tool_ok(["commit_action"], ["none", "prepare_action"], ["commit_action"])
    assert not tool_ok(["get_order_status"], ["none"], [])


def test_prompt_file_is_well_formed():
    prompts = yaml.safe_load(Path(__file__).with_name("benchmark_prompts.yaml").read_text("utf-8"))
    assert len(prompts) == 10
    assert len({p["id"] for p in prompts}) == 10
    for p in prompts:
        assert p["lang"] in ("bn", "en", "banglish")
        assert set(p["expect"]) <= TOOL_NAMES | {"none"}
        assert set(p.get("forbid", [])) <= TOOL_NAMES

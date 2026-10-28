from voice_latency_report import percentile, render, summarize, verdict


def rows(v2v):
    return [{"v2v_ms": v, "eou_ms": None, "session_id": "s"} for v in v2v]


def test_percentile():
    assert percentile([100, 200, 300, 400, 500], 0.9) == 500
    assert percentile([100, 200, 300, 400, 500], 0.5) == 300
    assert percentile([7], 0.9) == 7


def test_summarize_skips_missing_values():
    s = summarize(
        [
            {"v2v_ms": 1000, "eou_ms": 400},
            {"v2v_ms": 1400, "eou_ms": None},
            {"v2v_ms": None, "eou_ms": 500},
        ]
    )
    assert s["v2v_ms"] == {"n": 2, "median": 1200, "p90": 1400}
    assert s["eou_ms"]["n"] == 2
    assert "stt_ms" not in s


def test_verdict_against_the_prd_targets():
    assert "stretch" in verdict(summarize(rows([900, 1000, 1100])))
    assert "meets the target" in verdict(summarize(rows([1300, 1400, 1450])))
    assert "misses" in verdict(summarize(rows([1600, 1800, 2000])))
    assert "No voice-to-voice" in verdict({})


def test_render_has_a_row_per_recorded_stage():
    text = render(summarize(rows([1000, 1200])), 7, 2)
    assert "| Voice-to-voice | 2 | 1,100 ms |" in text and "2 voice calls" in text

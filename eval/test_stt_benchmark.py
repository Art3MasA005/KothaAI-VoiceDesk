"""Scoring and audio loading for the STT benchmark (no network)."""

import wave
from pathlib import Path

import yaml
from stt_benchmark import (
    CLIPS,
    Result,
    char_errors,
    digit_stream,
    entities_correct,
    load_pcm16k,
    normalize,
    report,
    word_errors,
)


def test_normalize_drops_punctuation_and_unifies_digits():
    assert normalize("অর্ডার ডিবি ১০২৩৪, ঠিক আছে।") == "অর্ডার ডিবি 10234 ঠিক আছে"
    assert normalize("My order is DB-10241!") == "my order is db 10241"


def test_word_and_char_errors():
    assert word_errors("আমার অর্ডার কোথায়", "আমার অর্ডার কোথায়") == (0, 3)
    assert word_errors("আমার অর্ডার কোথায়", "আমার কোথায়") == (1, 3)
    assert word_errors("a b c", "a x c d") == (2, 3)
    assert char_errors("abc", "abd") == (1, 3)


def test_digit_stream_reads_numerals_and_spoken_digits():
    assert digit_stream("অর্ডার ডিবি ১০২৩৪") == "10234"
    assert digit_stream("ডিবি এক শূন্য দুই তিন চার") == "10234"
    assert digit_stream("order DB one zero two three four") == "10234"
    assert digit_stream("DB-10 234") == "10234"  # an STT that splits the number still counts


def test_entities_need_an_exact_unbroken_run():
    assert entities_correct(["10234", "5645"], "ডিবি ১০২৩৪ শেষ চার সংখ্যা ৫৬৪৫") == (2, 2)
    assert entities_correct(["10234"], "ডিবি ১০২৩৫") == (0, 1)  # one wrong digit fails
    assert entities_correct([], "anything") == (0, 0)


def test_load_pcm16k_resamples_to_16khz_mono(tmp_path):
    path = tmp_path / "t.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes(bytes(44100 * 2 * 2))  # 1 s of stereo silence
    pcm = load_pcm16k(path)
    assert abs(len(pcm) // 2 - 16000) < 400  # ~1 s of 16 kHz mono samples


def test_script_is_30_unique_clips_with_entities_as_strings():
    script = yaml.safe_load((CLIPS / "script.yaml").read_text(encoding="utf-8"))
    assert [c["id"] for c in script] == [f"{i:02d}" for i in range(1, 31)]
    for clip in script:
        assert clip["say"].strip() and clip["kind"]
        assert all(isinstance(e, str) for e in clip.get("entities", []))
        for e in clip.get("entities", []):  # the reference sentence must contain the entity
            assert e in digit_stream(clip["say"]), clip["id"]


def test_report_has_a_row_per_provider():
    ok = Result(
        "soniox",
        "01",
        "order",
        "আমার",
        hypothesis="আমার",
        delay_ms=300.0,
        word_err=(0, 1),
        char_err=(0, 4),
        entities=(2, 2),
    )
    bad = Result("deepgram", "01", "order", "আমার", error="TimeoutError")
    text = report([ok, bad], 1, realtime=True)
    assert "| soniox | 1/1 | 0.0% |" in text and "| deepgram | 0/1 |" in text
    assert isinstance(Path(CLIPS), Path)

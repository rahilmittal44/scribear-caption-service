import wave
from unittest.mock import Mock

import pytest
from captioning.lecture import caption_span, spans
from captioning.webvtt import to_webvtt


def test_short_and_variable_length():
    assert list(spans(1100, [])) == [(0, 1100)]
    assert list(spans(31000, [(11680, 11720)])) == [
        (0, 11700),
        (11700, 23700),
        (23700, 31000),
    ]


def test_long_silence_preserves_absolute_time():
    assert list(spans(6000, [(500, 3000)])) == [(0, 520), (2980, 6000)]
    vtt = to_webvtt("_ [T:20] hello [T:75]", offset_cs=2980)
    assert "00:00:30.000 --> 00:00:30.550" in vtt


def test_rollover_and_invalid_timing():
    assert "00:00:10.110" in to_webvtt("first [T:968] last [T:11]")
    with pytest.raises(ValueError, match="exceeds audio duration"):
        to_webvtt("first [T:968] last [T:11]", duration_cs=990)


def test_resume_reuses_audio(tmp_path, monkeypatch):
    with wave.open(str(tmp_path / "audio.wav"), "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", ""))
        out.writeframes(bytes(32000))
    lumen = Mock(return_value="hello [T:99]")
    monkeypatch.setattr("captioning.lecture.timestamped_text", lumen)

    with wave.open(str(tmp_path / "audio.wav"), "rb") as audio:
        first = caption_span(audio, 0, 100, tmp_path, "dummy")

        assert caption_span(audio, 0, 100, tmp_path, "dummy") == first
    lumen.assert_called_once()

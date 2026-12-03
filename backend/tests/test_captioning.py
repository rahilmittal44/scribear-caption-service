import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from captioning.lecture import caption_span, spans
from captioning.webvtt import to_webvtt


class CaptioningTests(unittest.TestCase):
    def test_short_and_variable_length(self):
        self.assertEqual(list(spans(1100, [])), [(0, 1100)])
        self.assertEqual(
            list(spans(31000, [(11680, 11720)])),
            [(0, 11700), (11700, 23700), (23700, 31000)],
        )

    def test_long_silence_preserves_absolute_time(self):
        self.assertEqual(list(spans(6000, [(500, 3000)])), [(0, 520), (2980, 6000)])
        vtt = to_webvtt("_ [T:20] hello [T:75]", offset_cs=2980)
        self.assertIn("00:00:30.000 --> 00:00:30.550", vtt)

    def test_rollover_and_invalid_timing(self):
        self.assertIn("00:00:10.110", to_webvtt("first [T:968] last [T:11]"))
        with self.assertRaises(ValueError):
            to_webvtt("first [T:968] last [T:11]", duration_cs=990)

    def test_resume_reuses_audio(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            with wave.open(str(cache / "audio.wav"), "wb") as out:
                out.setparams((1, 2, 16000, 0, "NONE", ""))
                out.writeframes(bytes(32000))
            with (
                wave.open(str(cache / "audio.wav"), "rb") as audio,
                patch(
                    "captioning.lecture.timestamped_text", return_value="hello [T:99]"
                ) as api,
            ):
                first = caption_span(audio, 0, 100, cache, "dummy")
                self.assertEqual(caption_span(audio, 0, 100, cache, "dummy"), first)
                api.assert_called_once()

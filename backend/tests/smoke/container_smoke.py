"""Exercise the installed backend package, FFmpeg, and job volume with no API call."""

import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from captioning import LumenSettings, caption_file


def check_container(jobs_root):
    with TemporaryDirectory(dir=jobs_root) as temp:
        job = Path(temp)
        media = job / "audio.wav"
        rate = 16_000
        with wave.open(str(media), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(rate)
            wav.writeframes(bytes(2 * rate))

        output = job / f"{job.name}.vtt"
        with patch(
            "captioning.lecture.timestamped_text", return_value="hello [T:80]"
        ) as lumen:
            caption_file(
                media, output, settings=LumenSettings(api_key="offline-smoke-test")
            )
            lumen.assert_called_once()
        assert output.read_text() == "WEBVTT\n\n00:00:00.000 --> 00:00:00.800\nhello\n"
        print("Captioning smoke test passed")


if __name__ == "__main__":
    check_container(Path("/data/jobs"))

"""Exercise the installed backend package, FFmpeg, Deno and job volume offline."""

import shutil
import subprocess
import wave
from importlib.util import find_spec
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


def check_youtube_runtime():
    # yt-dlp needs a JavaScript runtime and its solver scripts for YouTube.
    deno = shutil.which("deno")
    assert deno, "deno is not on PATH"
    subprocess.run([deno, "--version"], check=True, capture_output=True)  # noqa: S603  # A fixed command.
    assert find_spec("yt_dlp_ejs"), "yt-dlp-ejs is not installed"

    print("YouTube runtime smoke test passed")


if __name__ == "__main__":
    check_container(Path("/data/jobs"))
    check_youtube_runtime()

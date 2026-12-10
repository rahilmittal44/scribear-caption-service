from pathlib import Path

import pytest
from captioning import MediaRejectedError, download_audio
from captioning.youtube import MAX_DURATION_SECONDS

VIDEO_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


class FakeYoutubeDL:
    """Stands in for yt_dlp.YoutubeDL: reports a video and "downloads" it."""

    duration: int | None = 600

    def __init__(self, options):
        self.options = options

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def extract_info(self, url, *, download):
        assert url == VIDEO_URL
        assert download is False
        return {"id": "dQw4w9WgXcQ", "ext": "m4a", "duration": self.duration}

    def process_ie_result(self, info, *, download):
        assert download is True
        path = self.options["outtmpl"].replace("%(ext)s", info["ext"])
        Path(path).write_bytes(b"audio")
        return {**info, "requested_downloads": [{"filepath": path}]}


@pytest.fixture
def youtube(monkeypatch):
    monkeypatch.setattr("captioning.youtube.YoutubeDL", FakeYoutubeDL)
    return FakeYoutubeDL


def test_downloads_the_audio_into_the_job_directory(youtube, tmp_path):
    media = download_audio(VIDEO_URL, tmp_path)

    assert media == tmp_path / "media.m4a"
    assert media.read_bytes() == b"audio"


@pytest.mark.parametrize(
    "duration",
    [None, MAX_DURATION_SECONDS + 1],
    ids=["live stream", "too long"],
)
def test_rejects_live_and_overlong_videos_before_downloading(
    youtube, monkeypatch, tmp_path, duration
):
    monkeypatch.setattr(youtube, "duration", duration)

    with pytest.raises(MediaRejectedError, match="finished videos up to 4 hours"):
        download_audio(VIDEO_URL, tmp_path)
    assert not list(tmp_path.iterdir())

"""Download a YouTube video's audio track with yt-dlp."""

from pathlib import Path
from typing import Any

from yt_dlp import YoutubeDL

# Long enough for any lecture; longer videos would spend hours of Lumen quota.
MAX_DURATION_HOURS = 4
SECONDS_PER_HOUR = 60 * 60
MAX_DURATION_SECONDS = MAX_DURATION_HOURS * SECONDS_PER_HOUR
SOCKET_TIMEOUT_SECONDS = 30
# The file name is fixed so a retried job finds, and keeps, an earlier download.
MEDIA_STEM = "media"


class MediaRejectedError(ValueError):
    """The video can never be captioned, so retrying would not help."""


def download_audio(url: str, directory: Path) -> Path:
    """Download the best audio-only format of one video into directory.

    yt-dlp skips a file that a previous attempt finished downloading.
    """
    options = {
        "format": "bestaudio/best",
        "outtmpl": str(directory / f"{MEDIA_STEM}.%(ext)s"),
        "noplaylist": True,
        "socket_timeout": SOCKET_TIMEOUT_SECONDS,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
    }
    with YoutubeDL(options) as ydl:
        info: dict[str, Any] = ydl.extract_info(url, download=False)
        duration = info.get("duration")
        # Live streams have no duration yet.
        if duration is None or duration > MAX_DURATION_SECONDS:
            message = f"Only finished videos up to {MAX_DURATION_HOURS} hours long can be captioned."
            raise MediaRejectedError(message)
        info = ydl.process_ie_result(info, download=True)
    return Path(info["requested_downloads"][0]["filepath"])

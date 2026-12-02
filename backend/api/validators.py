import re
from urllib.parse import parse_qs, urlsplit

YOUTUBE_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
YOUTUBE_HOSTS = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
    }
)
YOUTU_BE_HOSTS = frozenset({"youtu.be", "www.youtu.be"})
MAX_URL_LENGTH = 2048


class InvalidMediaUrlError(ValueError):
    """Raised when a submitted URL is not a supported public YouTube video URL."""


def _extract_video_id(parsed) -> str | None:
    host = (parsed.hostname or "").lower()
    path_parts = [part for part in parsed.path.split("/") if part]

    if host in YOUTU_BE_HOSTS:
        if len(path_parts) == 1 and YOUTUBE_VIDEO_ID_RE.match(path_parts[0]):
            return path_parts[0]
        return None

    if host in YOUTUBE_HOSTS:
        if path_parts == ["watch"]:
            video_ids = parse_qs(parsed.query).get("v", [])
            if len(video_ids) == 1 and YOUTUBE_VIDEO_ID_RE.match(video_ids[0]):
                return video_ids[0]
            return None

        if (
            len(path_parts) == 2
            and path_parts[0] in {"shorts", "live", "embed"}
            and YOUTUBE_VIDEO_ID_RE.match(path_parts[1])
        ):
            return path_parts[1]

    return None


def normalize_youtube_url(raw_url: object) -> str:
    """Validate a public YouTube video URL and return its canonical watch URL."""
    if not isinstance(raw_url, str):
        raise InvalidMediaUrlError("Enter a supported public YouTube video URL.")

    candidate = raw_url.strip()
    if not candidate or len(candidate) > MAX_URL_LENGTH:
        raise InvalidMediaUrlError("Enter a supported public YouTube video URL.")

    try:
        parsed = urlsplit(candidate)
    except ValueError as exc:
        raise InvalidMediaUrlError(
            "Enter a supported public YouTube video URL."
        ) from exc

    if parsed.scheme.lower() not in {"http", "https"}:
        raise InvalidMediaUrlError("Enter a supported public YouTube video URL.")

    if parsed.username is not None or parsed.password is not None:
        raise InvalidMediaUrlError("Enter a supported public YouTube video URL.")

    video_id = _extract_video_id(parsed)
    if not video_id:
        raise InvalidMediaUrlError("Enter a supported public YouTube video URL.")

    return f"https://www.youtube.com/watch?v={video_id}"

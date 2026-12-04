import re
from urllib.parse import parse_qs, urlsplit

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

YOUTUBE_VIDEO_ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")
YOUTUBE_HOSTS = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
    }
)
YOUTU_BE_HOSTS = frozenset({"youtu.be", "www.youtu.be"})
VIDEO_PATH_PREFIXES = frozenset({"shorts", "live", "embed"})
INVALID_MEDIA_URL_MESSAGE = "Enter a supported public YouTube video URL."
PLAYLIST_MEDIA_URL_MESSAGE = (
    "This is a playlist link. Open one video from the playlist on YouTube and "
    "paste its link instead."
)
# Links copied from some apps or typed by hand leave out the scheme.
DEFAULT_URL_PREFIX = "https://"
validate_http_url = URLValidator(schemes=["http", "https"])


class InvalidMediaUrlError(ValueError):
    """Raised when a submitted URL is not a supported public YouTube video URL."""


def _extract_video_id(parsed) -> str | None:
    host = (parsed.hostname or "").lower()
    path_parts = [part for part in parsed.path.split("/") if part]

    if host in YOUTU_BE_HOSTS:
        # youtu.be/<id>
        match path_parts:
            case [video_id]:
                return video_id
        return None

    if host in YOUTUBE_HOSTS:
        match path_parts:
            # youtube.com/watch?v=<id>
            case ["watch"]:
                video_ids = parse_qs(parsed.query).get("v", [])
                return video_ids[0] if len(video_ids) == 1 else None
            # youtube.com/shorts/<id>, /live/<id>, /embed/<id>
            case [prefix, video_id] if prefix in VIDEO_PATH_PREFIXES:
                return video_id
    return None


def _is_playlist(parsed) -> bool:
    host = (parsed.hostname or "").lower()
    query = parse_qs(parsed.query)
    return (
        host in YOUTUBE_HOSTS | YOUTU_BE_HOSTS and "list" in query and "v" not in query
    )


def normalize_youtube_url(raw_url: object) -> str:
    """Validate a public YouTube video URL and return its canonical watch URL."""
    if not isinstance(raw_url, str):
        raise InvalidMediaUrlError(INVALID_MEDIA_URL_MESSAGE)

    candidate = raw_url.strip()
    if "://" not in candidate:
        candidate = DEFAULT_URL_PREFIX + candidate
    try:
        validate_http_url(candidate)
        parsed = urlsplit(candidate)
    except (ValidationError, ValueError) as exc:
        raise InvalidMediaUrlError(INVALID_MEDIA_URL_MESSAGE) from exc

    if parsed.username is not None or parsed.password is not None:
        raise InvalidMediaUrlError(INVALID_MEDIA_URL_MESSAGE)

    video_id = _extract_video_id(parsed)
    if video_id is None or not YOUTUBE_VIDEO_ID_RE.fullmatch(video_id):
        if _is_playlist(parsed):
            raise InvalidMediaUrlError(PLAYLIST_MEDIA_URL_MESSAGE)
        raise InvalidMediaUrlError(INVALID_MEDIA_URL_MESSAGE)

    return f"https://www.youtube.com/watch?v={video_id}"

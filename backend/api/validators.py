from urllib.parse import SplitResult, parse_qsl, urlencode, urlsplit, urlunsplit

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from yt_dlp.extractor.youtube import YoutubeIE, YoutubeTabIE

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


def _without_playlist(parsed: SplitResult) -> str:
    # yt-dlp's video extractor leaves any link with list= to its playlist
    # extractor, even one that names a video. Without list=, it is the video.
    query = [(key, value) for key, value in parse_qsl(parsed.query) if key != "list"]
    return urlunsplit(parsed._replace(query=urlencode(query)))


def _is_playlist(parsed: SplitResult, url: str) -> bool:
    has_list = any(key == "list" for key, _ in parse_qsl(parsed.query))
    return has_list and YoutubeTabIE.suitable(url)


def _parse(raw_url: object) -> tuple[SplitResult, str]:
    """Parse an http(s) link without credentials; add the scheme if it is missing."""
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
    return parsed, candidate


def normalize_youtube_url(raw_url: object) -> str:
    """Validate a public YouTube video URL and return its canonical watch URL.

    yt-dlp, which the worker uses to download the video, decides which links
    name a YouTube video. Only the video ID is kept, so the stored URL always
    points at youtube.com, whatever link form or mirror the user pasted.
    """
    parsed, candidate = _parse(raw_url)
    video_id = YoutubeIE.get_temp_id(_without_playlist(parsed))
    if video_id is None:
        if _is_playlist(parsed, candidate):
            raise InvalidMediaUrlError(PLAYLIST_MEDIA_URL_MESSAGE)
        raise InvalidMediaUrlError(INVALID_MEDIA_URL_MESSAGE)

    return f"https://www.youtube.com/watch?v={video_id}"

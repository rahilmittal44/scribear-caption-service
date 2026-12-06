import pytest

from api.validators import (
    INVALID_MEDIA_URL_MESSAGE,
    PLAYLIST_MEDIA_URL_MESSAGE,
    InvalidMediaUrlError,
    normalize_youtube_url,
)

CANONICAL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "http://youtube.com/watch?v=dQw4w9WgXcQ&t=42s",
        "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://music.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://youtu.be/dQw4w9WgXcQ",
        "https://youtu.be/dQw4w9WgXcQ?si=abc",
        "https://www.youtube.com/shorts/dQw4w9WgXcQ",
        "https://www.youtube.com/live/dQw4w9WgXcQ",
        "https://www.youtube.com/embed/dQw4w9WgXcQ",
        "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ",
        "youtube.com/watch?v=dQw4w9WgXcQ",
        "  youtu.be/dQw4w9WgXcQ  ",
        # A video opened from a playlist is that one video.
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL12345",
        "https://www.youtube.com/watch?list=PL12345&v=dQw4w9WgXcQ&index=3",
        # yt-dlp reads the first valid ID, and the canonical URL drops the rest.
        "https://youtu.be/dQw4w9WgXcQ/extra",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ&v=9bZkp7q19f0",
    ],
)
def test_accepts_and_canonicalizes_supported_youtube_urls(url):
    assert normalize_youtube_url(url) == CANONICAL


def test_keeps_only_the_video_id_from_a_mirror():
    # The stored link always points at youtube.com, whatever site was pasted.
    assert normalize_youtube_url("https://yewtu.be/watch?v=dQw4w9WgXcQ") == CANONICAL


@pytest.mark.parametrize(
    "url",
    [
        "",
        None,
        123,
        "not a url",
        "dQw4w9WgXcQ",
        "ftp://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "javascript:alert(1)",
        "https://vimeo.com/123456",
        "https://www.youtube.com/watch?v=too_short",
        "https://user:pass@www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com/channel/UC38IQsAvIsxxjztdMZQtwHA",
        "https://youtube.com.evil.example/watch?v=dQw4w9WgXcQ",
        "https://evil.example/watch?v=dQw4w9WgXcQ&list=PL12345",
    ],
)
def test_rejects_invalid_and_unsupported_urls(url):
    with pytest.raises(InvalidMediaUrlError):
        normalize_youtube_url(url)


@pytest.mark.parametrize(
    ("url", "message"),
    [
        pytest.param(
            "https://www.youtube.com/playlist?list=PL12345",
            PLAYLIST_MEDIA_URL_MESSAGE,
            id="playlist",
        ),
        pytest.param(
            "https://www.youtube.com/channel/UC38IQsAvIsxxjztdMZQtwHA",
            INVALID_MEDIA_URL_MESSAGE,
            id="channel",
        ),
        pytest.param(
            "https://evil.example/watch?list=PL12345",
            INVALID_MEDIA_URL_MESSAGE,
            id="list on another site",
        ),
        pytest.param(
            "https://vimeo.com/123456", INVALID_MEDIA_URL_MESSAGE, id="other site"
        ),
    ],
)
def test_explains_why_a_link_was_refused(url, message):
    with pytest.raises(InvalidMediaUrlError) as refused:
        normalize_youtube_url(url)

    assert str(refused.value) == message

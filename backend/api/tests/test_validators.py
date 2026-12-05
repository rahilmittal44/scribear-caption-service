import pytest

from api.validators import (
    INVALID_MEDIA_URL_MESSAGE,
    PLAYLIST_MEDIA_URL_MESSAGE,
    InvalidMediaUrlError,
    normalize_youtube_url,
)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "http://youtube.com/watch?v=dQw4w9WgXcQ&t=42s",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL12345",
        "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://youtu.be/dQw4w9WgXcQ",
        "https://youtu.be/dQw4w9WgXcQ?si=abc",
        "https://www.youtube.com/shorts/dQw4w9WgXcQ",
        "https://www.youtube.com/live/dQw4w9WgXcQ",
        "youtube.com/watch?v=dQw4w9WgXcQ",
        "  youtu.be/dQw4w9WgXcQ  ",
    ],
)
def test_accepts_and_canonicalizes_supported_youtube_urls(url):
    assert normalize_youtube_url(url) == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


@pytest.mark.parametrize(
    "url",
    [
        "",
        None,
        123,
        "not a url",
        "ftp://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "javascript:alert(1)",
        "https://vimeo.com/123456",
        "https://www.youtube.com/playlist?list=PL12345",
        "https://www.youtube.com/watch?v=too_short",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ%0A",
        "https://user:pass@www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://youtu.be/dQw4w9WgXcQ/extra",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ&v=9bZkp7q19f0",
        "https://www.youtube.com/channel/dQw4w9WgXcQ",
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
            "https://vimeo.com/123456", INVALID_MEDIA_URL_MESSAGE, id="other site"
        ),
    ],
)
def test_explains_why_a_link_was_refused(url, message):
    with pytest.raises(InvalidMediaUrlError) as refused:
        normalize_youtube_url(url)

    assert str(refused.value) == message

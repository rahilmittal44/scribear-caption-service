from django.test import SimpleTestCase

from api.validators import (
    INVALID_MEDIA_URL_MESSAGE,
    PLAYLIST_MEDIA_URL_MESSAGE,
    InvalidMediaUrlError,
    normalize_youtube_url,
)


class NormalizeYouTubeUrlTests(SimpleTestCase):
    def test_accepts_and_canonicalizes_supported_youtube_urls(self):
        expected = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        valid_urls = [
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
        ]
        for url in valid_urls:
            with self.subTest(url=url):
                self.assertEqual(normalize_youtube_url(url), expected)

    def test_rejects_invalid_and_unsupported_urls(self):
        invalid_urls = [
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
        ]
        for url in invalid_urls:
            with self.subTest(url=url), self.assertRaises(InvalidMediaUrlError):
                normalize_youtube_url(url)

    def test_explains_a_playlist_link(self):
        with self.assertRaisesMessage(InvalidMediaUrlError, PLAYLIST_MEDIA_URL_MESSAGE):
            normalize_youtube_url("https://www.youtube.com/playlist?list=PL12345")

    def test_gives_the_general_message_for_other_links(self):
        with self.assertRaisesMessage(InvalidMediaUrlError, INVALID_MEDIA_URL_MESSAGE):
            normalize_youtube_url("https://vimeo.com/123456")

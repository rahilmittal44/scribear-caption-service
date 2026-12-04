import { checkYoutubeUrl } from "./youtubeUrl";

// Includes every case in backend/api/tests/test_validators.py, so the client
// and server agree. Add a case to both when either validator changes.
describe("checkYoutubeUrl", () => {
  it.each([
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "http://youtube.com/watch?v=dQw4w9WgXcQ&t=42s",
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL12345",
    "https://m.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://youtu.be/dQw4w9WgXcQ?si=abc",
    // A blank second v is dropped by the server's parser, so it is still one video.
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&v=",
    "https://m.youtube.com/watch?v=dQw4w9WgXcQ&t=10",
    "https://music.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://youtu.be/dQw4w9WgXcQ",
    "https://www.youtu.be/dQw4w9WgXcQ?t=5",
    "https://www.youtube.com/shorts/dQw4w9WgXcQ",
    "https://www.youtube.com/live/dQw4w9WgXcQ",
    "https://www.youtube.com/embed/dQw4w9WgXcQ",
    "https://WWW.YouTube.com/watch?v=dQw4w9WgXcQ",
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123",
    "  https://youtu.be/dQw4w9WgXcQ  ",
  ])("accepts %s", (url) => {
    expect(checkYoutubeUrl(url)).toEqual({ ok: true, url: url.trim() });
  });

  it.each(["youtube.com/watch?v=dQw4w9WgXcQ", " www.youtube.com/shorts/dQw4w9WgXcQ", "youtu.be/dQw4w9WgXcQ"])(
    "adds https:// to %s",
    (url) => {
      expect(checkYoutubeUrl(url)).toEqual({ ok: true, url: `https://${url.trim()}` });
    },
  );

  it.each([
    "",
    "not a url",
    "vimeo.com/812345",
    "javascript:alert(1)",
    "ftp://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://vimeo.com/812345",
    "https://vimeo.com/123456",
    "https://www.youtube.com/watch?v=too_short",
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ%0A",
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&v=9bZkp7q19f0",
    "https://www.youtube.com/watch?v=",
    "https://user:pass@www.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://user@www.youtube.com/watch?v=dQw4w9WgXcQ",
    "https://www.youtube.com/watch?v=short",
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ&v=dQw4w9WgXcQ",
    "https://www.youtube.com/watch",
    "https://www.youtube.com/channel/dQw4w9WgXcQ",
    "https://www.youtube.com/shorts/dQw4w9WgXcQ/extra",
    "https://www.youtube.com/",
    "https://youtu.be/",
    "https://youtu.be/dQw4w9WgXcQ/extra",
    "https://youtu.be/too-long-video-id",
    "https://evil.example/watch?v=dQw4w9WgXcQ",
    "https://vimeo.com/playlist?list=PL123",
  ])("rejects %s as invalid", (url) => {
    expect(checkYoutubeUrl(url)).toEqual({ ok: false, reason: "invalid" });
  });

  it.each([
    "https://www.youtube.com/playlist?list=PL8dPuuaLjXtN0ge7yDk_UA0ldZJdhwkoV",
    "https://www.youtube.com/playlist?list=PL12345",
    "https://www.youtube.com/watch?v=&list=PL12345",
    "https://www.youtube.com/watch?list=PL8dPuuaLjXtN0ge7yDk_UA0ldZJdhwkoV",
    "https://youtu.be/?list=PL123",
  ])("explains that %s is a playlist", (url) => {
    expect(checkYoutubeUrl(url)).toEqual({ ok: false, reason: "playlist" });
  });
});

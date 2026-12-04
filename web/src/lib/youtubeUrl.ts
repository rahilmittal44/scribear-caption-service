// Mirrors backend/api/validators.py so most mistakes are caught before a request.
// The server stays the authority: a 400 INVALID_MEDIA_URL shows the same error.
// One addition: a link pasted without its scheme gets https://, which the server requires.

const YOUTUBE_VIDEO_ID = /^[A-Za-z0-9_-]{11}$/;
const YOUTUBE_HOSTS = new Set([
  "youtube.com",
  "www.youtube.com",
  "m.youtube.com",
  "music.youtube.com",
]);
const YOUTU_BE_HOSTS = new Set(["youtu.be", "www.youtu.be"]);
const VIDEO_PATH_PREFIXES = new Set(["shorts", "live", "embed"]);
const HAS_SCHEME = /^[a-z][a-z0-9+.-]*:/i;

export type UrlCheck =
  | { ok: true; url: string }
  | { ok: false; reason: "invalid" | "playlist" };

/** The `v` values, without blank ones, which the server's parser also drops. */
function videoIdParams(parsed: URL): string[] {
  return parsed.searchParams.getAll("v").filter(Boolean);
}

function extractVideoId(parsed: URL): string | null {
  const host = parsed.hostname.toLowerCase();
  const parts = parsed.pathname.split("/").filter(Boolean);
  const [first, second] = parts;

  if (YOUTU_BE_HOSTS.has(host)) {
    return parts.length === 1 && first ? first : null;
  }
  if (YOUTUBE_HOSTS.has(host)) {
    if (parts.length === 1 && first === "watch") {
      const [id, ...others] = videoIdParams(parsed);
      return id && others.length === 0 ? id : null;
    }
    if (parts.length === 2 && first && second && VIDEO_PATH_PREFIXES.has(first)) {
      return second;
    }
  }
  return null;
}

export function checkYoutubeUrl(raw: string): UrlCheck {
  const trimmed = raw.trim();
  const candidate = HAS_SCHEME.test(trimmed) ? trimmed : `https://${trimmed}`;
  let parsed: URL;
  try {
    parsed = new URL(candidate);
  } catch {
    return { ok: false, reason: "invalid" };
  }
  if (
    (parsed.protocol !== "http:" && parsed.protocol !== "https:") ||
    parsed.username ||
    parsed.password
  ) {
    return { ok: false, reason: "invalid" };
  }

  const videoId = extractVideoId(parsed);
  if (videoId && YOUTUBE_VIDEO_ID.test(videoId)) {
    return { ok: true, url: candidate };
  }

  const host = parsed.hostname.toLowerCase();
  const isYoutube = YOUTUBE_HOSTS.has(host) || YOUTU_BE_HOSTS.has(host);
  if (isYoutube && parsed.searchParams.has("list") && videoIdParams(parsed).length === 0) {
    return { ok: false, reason: "playlist" };
  }
  return { ok: false, reason: "invalid" };
}

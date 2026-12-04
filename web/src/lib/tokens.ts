// The session's job list does not include tracking tokens, so remember the
// token returned at submission to rebuild a job's shareable link later.

const STORAGE_KEY = "scribear.trackingTokens";
const HASH_PREFIX = "#token=";

function readAll(): Record<string, string> {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "{}");
    return parsed && typeof parsed === "object" && !Array.isArray(parsed)
      ? (parsed as Record<string, string>)
      : {};
  } catch {
    return {};
  }
}

export function getToken(jobId: string): string | null {
  const token = readAll()[jobId];
  return typeof token === "string" && token ? token : null;
}

export function saveToken(jobId: string, token: string): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...readAll(), [jobId]: token }));
  } catch {
    // Storage can be full or blocked. The session cookie still opens the job.
  }
}

/**
 * Read the token from a tracking link fragment such as `#token=abc`. Anything a
 * chat app or mail client appended after `&` is not part of the token.
 */
export function tokenFromHash(hash: string): string | null {
  if (!hash.startsWith(HASH_PREFIX)) return null;
  const [token] = hash.slice(HASH_PREFIX.length).split("&");
  return token || null;
}

export function trackingPath(jobId: string, token: string | null): string {
  return `/jobs/${jobId}${token ? HASH_PREFIX + token : ""}`;
}

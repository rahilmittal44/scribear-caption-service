const HASH_PREFIX = "#token=";

/**
 * Read the token from a tracking link fragment such as `#token=abc`. Anything a
 * chat app or mail client appended after `&` is not part of the token.
 */
export function tokenFromHash(hash: string): string | null {
  if (!hash.startsWith(HASH_PREFIX)) return null;
  const [token] = hash.slice(HASH_PREFIX.length).split("&");
  return token || null;
}

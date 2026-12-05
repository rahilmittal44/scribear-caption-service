/**
 * Read the token from a tracking link fragment such as `#token=abc`. Anything a
 * chat app or mail client appended after `&` is a separate parameter.
 */
export function tokenFromHash(hash: string): string | null {
  return new URLSearchParams(hash.slice(1)).get("token") || null;
}

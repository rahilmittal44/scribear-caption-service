import { useCallback, useEffect, useRef, useState } from "react";

const MS_PER_SECOND = 1_000;
export const POLL_INTERVAL_MS = 5_000;
export const RETRY_INTERVAL_MS = 30_000;
export const RETRY_INTERVAL_SECONDS = RETRY_INTERVAL_MS / MS_PER_SECOND;

export interface Polling {
  /** The latest check could not reach the server. This is not a job failure. */
  failing: boolean;
  lastCheckedAt: Date | null;
  checkNow: () => void;
}

/**
 * Call `load` now and hand its result to `apply`, then repeat every few seconds
 * while `apply` returns true. A rejected `load` is retried at the slower
 * reconnect interval.
 *
 * `apply` is where the caller stores the result. It is skipped for a load that
 * was superseded by `checkNow` or by unmounting, so a slow old response can
 * never overwrite a newer one.
 */
export function usePolling<T>(load: () => Promise<T>, apply: (value: T) => boolean): Polling {
  const [failing, setFailing] = useState(false);
  const [lastCheckedAt, setLastCheckedAt] = useState<Date | null>(null);
  const [restart, setRestart] = useState(0);
  const latest = useRef({ load, apply });

  useEffect(() => {
    latest.current = { load, apply };
  }, [load, apply]);

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;

    const run = async () => {
      let delay: number | null;
      try {
        const value = await latest.current.load();
        if (cancelled) return;
        const keepPolling = latest.current.apply(value);
        setFailing(false);
        setLastCheckedAt(new Date());
        delay = keepPolling ? POLL_INTERVAL_MS : null;
      } catch {
        if (cancelled) return;
        setFailing(true);
        delay = RETRY_INTERVAL_MS;
      }
      if (delay !== null) timer = window.setTimeout(() => void run(), delay);
    };
    void run();

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [restart]);

  const checkNow = useCallback(() => setRestart((count) => count + 1), []);
  return { failing, lastCheckedAt, checkNow };
}

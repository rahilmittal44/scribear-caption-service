import { QueryClient, type Query } from "@tanstack/react-query";

const MS_PER_SECOND = 1_000;
export const POLL_INTERVAL_MS = 5_000;
export const RETRY_INTERVAL_MS = 30_000;
export const RETRY_INTERVAL_SECONDS = RETRY_INTERVAL_MS / MS_PER_SECOND;
export const JOBS_QUERY_KEY = ["jobs"];

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      // A failed check shows its own banner and is retried by pollWhile, not by
      // TanStack's quick retries, which would hide a lost connection for seconds.
      queries: { retry: false, refetchIntervalInBackground: true },
      mutations: { retry: false },
    },
  });
}

/**
 * A refetchInterval that checks again every few seconds while `keepPolling`
 * holds, and at the slower reconnect interval after a check failed.
 */
export function pollWhile<T>(keepPolling: (data: T) => boolean) {
  return (query: Query<T>): number | false => {
    if (query.state.status === "error") return RETRY_INTERVAL_MS;
    const { data } = query.state;
    return data !== undefined && keepPolling(data) ? POLL_INTERVAL_MS : false;
  };
}

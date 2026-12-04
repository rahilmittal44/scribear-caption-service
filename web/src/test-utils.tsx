import type { JobDetail, JobStatus, JobSummary } from "./lib/api";

export const JOB_ID = "3f2b8c1e-5d4a-4b6f-9a7e-1c2d3e4f5a6b";
export const OTHER_JOB_ID = "9a1b2c3d-4e5f-4a6b-8c7d-0e1f2a3b4c5d";
export const TOKEN = `${JOB_ID}:signature`;
export const VIDEO_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ";

type Handler = (url: string, init: RequestInit) => Response | Promise<Response>;

/** Replace fetch with a handler and return the mock so calls can be inspected. */
export function stubFetch(handler: Handler) {
  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) =>
    handler(String(input), init ?? {}),
  );
  vi.stubGlobal("fetch", mock);
  return mock;
}

export function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

export function apiError(status: number, code: string, message: string, headers = {}): Response {
  return json({ error: { code, message } }, status, headers);
}

export function detail(status: JobStatus, overrides: Partial<JobDetail> = {}): JobDetail {
  return {
    job_id: JOB_ID,
    status,
    result_url: status === "completed" ? `/api/jobs/${JOB_ID}/result/` : null,
    error:
      status === "failed"
        ? { code: "CAPTIONING_FAILED", message: "Could not generate captions for this job." }
        : null,
    ...overrides,
  };
}

export function summary(status: JobStatus, overrides: Partial<JobSummary> = {}): JobSummary {
  return {
    ...detail(status),
    media_url: VIDEO_URL,
    tracking_url: `/jobs/${JOB_ID}`,
    created_at: new Date().toISOString(),
    ...overrides,
  };
}

export function headersOf(init: RequestInit): Record<string, string> {
  return (init.headers ?? {}) as Record<string, string>;
}

/** Let pending promises and the timers they schedule settle under fake timers. */
export async function advance(ms: number): Promise<void> {
  const { act } = await import("@testing-library/react");
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

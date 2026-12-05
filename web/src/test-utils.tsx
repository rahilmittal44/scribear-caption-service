import { QueryClientProvider } from "@tanstack/react-query";
import { act, render } from "@testing-library/react";
import type { ReactElement } from "react";
import { createBrowserRouter, RouterProvider, type RouteObject } from "react-router";

import { App, routes } from "./App";
import type { JobDetail, JobStatus, JobSummary } from "./lib/api";
import { createQueryClient } from "./lib/queries";

export const JOB_ID = "3f2b8c1e-5d4a-4b6f-9a7e-1c2d3e4f5a6b";
export const OTHER_JOB_ID = "9a1b2c3d-4e5f-4a6b-8c7d-0e1f2a3b4c5d";
export const TOKEN = `${JOB_ID}:signature`;
export const VIDEO_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ";

type Handler = (url: string, init: RequestInit) => Response | Promise<Response>;

/** Replace fetch with a handler and return the mock so calls can be inspected. */
export function stubFetch(handler: Handler) {
  // The API client always passes a path string.
  const mock = vi.fn(async (input: string, init?: RequestInit) => handler(input, init ?? {}));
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
    tracking_url: `/jobs/${JOB_ID}#token=${TOKEN}`,
    result_url: status === "completed" ? `/api/jobs/${JOB_ID}/result/?token=${TOKEN}` : null,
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
    created_at: new Date().toISOString(),
    ...overrides,
  };
}

export function headersOf(init: RequestInit): Record<string, string> {
  return (init.headers ?? {}) as Record<string, string>;
}

/** Let pending promises and the timers they schedule settle under fake timers. */
export async function advance(ms: number): Promise<void> {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

function renderRoutes(pageRoutes: RouteObject[]) {
  const router = createBrowserRouter(pageRoutes);
  const view = render(
    <QueryClientProvider client={createQueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return { ...view, router };
}

/** Render one page at the current address, as the app would. */
export function renderPage(page: ReactElement) {
  return renderRoutes([{ path: "*", element: page }]);
}

/** Render the whole app at the current address. */
export function renderApp() {
  const router = createBrowserRouter(routes);
  return { ...render(<App router={router} />), router };
}

// Client for the Django jobs API in backend/api/views.py.

export type JobStatus = "queued" | "processing" | "completed" | "failed";

export interface JobError {
  code: string;
  message: string;
}

export interface JobDetail {
  job_id: string;
  status: JobStatus;
  /** The shareable tracking link, with its token. */
  tracking_url: string;
  /** A download link that works on its own, or null until captions are ready. */
  result_url: string | null;
  error: JobError | null;
}

export interface JobSummary extends JobDetail {
  media_url: string;
  created_at: string;
}

export interface AcceptedJob {
  job_id: string;
  status: JobStatus;
  tracking_url: string;
}

/** The server answered with an error status. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

// A request with no answer by now counts as a connection problem, so polling
// can show its banner and retry instead of waiting forever. Any error other
// than ApiError means the server's answer is unknown.
const REQUEST_TIMEOUT_MS = 20_000;
const JSON_HEADERS = { "Content-Type": "application/json" };

export function isUnfinished(status: JobStatus): boolean {
  return status === "queued" || status === "processing";
}

async function toApiError(response: Response): Promise<ApiError> {
  let code = `HTTP_${response.status}`;
  let message = "";
  try {
    const body: unknown = await response.json();
    const error = (body as { error?: Partial<JobError> } | null)?.error;
    if (typeof error?.code === "string") code = error.code;
    if (typeof error?.message === "string") message = error.message;
  } catch {
    // A gateway error page from Nginx is HTML, not the API's JSON error body.
  }
  return new ApiError(response.status, code, message);
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  const response = await fetch(path, {
    credentials: "same-origin",
    signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    ...init,
  });
  if (!response.ok) throw await toApiError(response);
  return response;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init);
  return (await response.json()) as T;
}

function readCookie(name: string): string {
  const prefix = `${name}=`;
  const entry = document.cookie.split("; ").find((part) => part.startsWith(prefix));
  return entry ? decodeURIComponent(entry.slice(prefix.length)) : "";
}

export async function submitJob(mediaUrl: string, idempotencyKey: string): Promise<AcceptedJob> {
  // The session call sets the session and csrftoken cookies a submission needs.
  await request("/api/session/", { method: "POST", headers: JSON_HEADERS, body: "{}" });
  return requestJson<AcceptedJob>("/api/jobs/", {
    method: "POST",
    headers: {
      ...JSON_HEADERS,
      "X-CSRFToken": readCookie("csrftoken"),
      "Idempotency-Key": idempotencyKey,
    },
    body: JSON.stringify({ media_url: mediaUrl }),
  });
}

export async function listJobs(): Promise<JobSummary[]> {
  const body = await requestJson<{ jobs: JobSummary[] }>("/api/jobs/");
  return body.jobs;
}

export function getJob(jobId: string, token: string | null): Promise<JobDetail> {
  return requestJson<JobDetail>(`/api/jobs/${jobId}/`, {
    headers: token ? { Authorization: `Bearer ${token}` } : undefined,
  });
}

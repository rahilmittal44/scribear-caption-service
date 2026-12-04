// Client for the Django jobs API in backend/api/views.py.

export type JobStatus = "queued" | "processing" | "completed" | "failed";

export interface JobError {
  code: string;
  message: string;
}

export interface JobDetail {
  job_id: string;
  status: JobStatus;
  result_url: string | null;
  error: JobError | null;
}

export interface JobSummary extends JobDetail {
  media_url: string;
  tracking_url: string;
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
    readonly retryAfterSeconds: number | null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/** No usable answer arrived, so the outcome of the request is unknown. */
export class NetworkError extends Error {
  constructor() {
    super("The request did not reach the server.");
    this.name = "NetworkError";
  }
}

const MS_PER_SECOND = 1000;
// A request with no answer by now counts as a connection problem, so polling
// can show its banner and retry instead of waiting forever.
const REQUEST_TIMEOUT_MS = 20_000;
// Safari cancels a download whose object URL is released in the same tick.
const OBJECT_URL_LIFETIME_MS = 60_000;
const JSON_HEADERS = { "Content-Type": "application/json" };

export function isUnfinished(status: JobStatus): boolean {
  return status === "queued" || status === "processing";
}

function parseRetryAfter(value: string | null): number | null {
  if (!value) return null;
  if (/^\d+$/.test(value.trim())) return Number(value);
  const date = Date.parse(value);
  if (Number.isNaN(date)) return null;
  return Math.max(0, Math.round((date - Date.now()) / MS_PER_SECOND));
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
  return new ApiError(
    response.status,
    code,
    message,
    parseRetryAfter(response.headers.get("Retry-After")),
  );
}

async function request(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, {
      credentials: "same-origin",
      signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
      ...init,
    });
  } catch {
    throw new NetworkError();
  }
  if (!response.ok) throw await toApiError(response);
  return response;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init);
  try {
    return (await response.json()) as T;
  } catch {
    throw new NetworkError();
  }
}

function readCookie(name: string): string {
  const prefix = `${name}=`;
  const entry = document.cookie.split("; ").find((part) => part.startsWith(prefix));
  return entry ? decodeURIComponent(entry.slice(prefix.length)) : "";
}

function bearer(token: string | null): HeadersInit | undefined {
  return token ? { Authorization: `Bearer ${token}` } : undefined;
}

/** A fresh Idempotency-Key. Works without a secure context, unlike randomUUID. */
export function newIdempotencyKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

export async function submitJob(
  mediaUrl: string,
  idempotencyKey: string,
): Promise<AcceptedJob> {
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
  return requestJson<JobDetail>(`/api/jobs/${jobId}/`, { headers: bearer(token) });
}

/** Fetch the VTT and hand it to the browser as a file download. */
export async function downloadCaptions(jobId: string, token: string | null): Promise<void> {
  const response = await request(`/api/jobs/${jobId}/result/`, { headers: bearer(token) });
  let blob: Blob;
  try {
    blob = await response.blob();
  } catch {
    throw new NetworkError();
  }
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = `${jobId}.vtt`;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), OBJECT_URL_LIFETIME_MS);
}

import { apiError, headersOf, JOB_ID, json, stubFetch, TOKEN, VIDEO_URL } from "../test-utils";
import {
  ApiError,
  downloadCaptions,
  getJob,
  isUnfinished,
  listJobs,
  NetworkError,
  newIdempotencyKey,
  submitJob,
} from "./api";

describe("isUnfinished", () => {
  it("is true only while a job can still change", () => {
    expect(isUnfinished("queued")).toBe(true);
    expect(isUnfinished("processing")).toBe(true);
    expect(isUnfinished("completed")).toBe(false);
    expect(isUnfinished("failed")).toBe(false);
  });
});

describe("newIdempotencyKey", () => {
  it("returns a fresh 32-character hex key each time", () => {
    const key = newIdempotencyKey();
    expect(key).toMatch(/^[0-9a-f]{32}$/);
    expect(newIdempotencyKey()).not.toBe(key);
  });
});

describe("submitJob", () => {
  it("starts a session, then posts the job with the CSRF token and key", async () => {
    const accepted = { job_id: JOB_ID, status: "queued", tracking_url: `/jobs/${JOB_ID}#token=t` };
    const fetchMock = stubFetch((url) => {
      if (url === "/api/session/") {
        document.cookie = "csrftoken=csrf%2Fvalue; path=/";
        return new Response(null, { status: 204 });
      }
      return json(accepted, 202);
    });

    await expect(submitJob(VIDEO_URL, "key-1")).resolves.toEqual(accepted);

    const [sessionCall, jobCall] = fetchMock.mock.calls;
    expect(sessionCall?.[0]).toBe("/api/session/");
    expect(sessionCall?.[1]).toMatchObject({ method: "POST", body: "{}" });
    expect(jobCall?.[0]).toBe("/api/jobs/");
    expect(jobCall?.[1]).toMatchObject({
      method: "POST",
      credentials: "same-origin",
      body: JSON.stringify({ media_url: VIDEO_URL }),
    });
    expect(headersOf(jobCall?.[1] ?? {})).toEqual({
      "Content-Type": "application/json",
      "X-CSRFToken": "csrf/value",
      "Idempotency-Key": "key-1",
    });
  });

  it("sends an empty CSRF header when the cookie is missing", async () => {
    const fetchMock = stubFetch((url) =>
      url === "/api/session/"
        ? new Response(null, { status: 204 })
        : apiError(403, "CSRF_FAILED", "Missing or invalid CSRF token."),
    );
    await expect(submitJob(VIDEO_URL, "key-1")).rejects.toMatchObject({
      status: 403,
      code: "CSRF_FAILED",
    });
    expect(headersOf(fetchMock.mock.calls[1]?.[1] ?? {})["X-CSRFToken"]).toBe("");
  });

  it("does not post a job when the session call fails", async () => {
    const fetchMock = stubFetch(() => new Response("<html>Bad Gateway</html>", { status: 502 }));
    await expect(submitJob(VIDEO_URL, "key-1")).rejects.toMatchObject({
      status: 502,
      code: "HTTP_502",
      message: "",
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("error handling", () => {
  it("reports the API's error code and message", async () => {
    stubFetch(() => apiError(429, "TOO_MANY_UNFINISHED_JOBS", "Too many active jobs."));
    const error = await listJobs().catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 429,
      code: "TOO_MANY_UNFINISHED_JOBS",
      message: "Too many active jobs.",
      retryAfterSeconds: null,
    });
  });

  it.each([
    [{ error: "text" }, 500],
    [{ error: { code: 7, message: null } }, 500],
    [null, 500],
  ])("falls back to the status for an unexpected error body %j", async (body, status) => {
    stubFetch(() => json(body, status));
    await expect(listJobs()).rejects.toMatchObject({ code: "HTTP_500", message: "" });
  });

  it("reads Retry-After in seconds", async () => {
    stubFetch(() => apiError(429, "RATE", "Slow down.", { "Retry-After": "120" }));
    await expect(listJobs()).rejects.toMatchObject({ retryAfterSeconds: 120 });
  });

  it("reads Retry-After as a date", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-12-03T10:00:00Z"));
    stubFetch(() =>
      apiError(429, "RATE", "Slow down.", { "Retry-After": "Thu, 03 Dec 2026 10:05:00 GMT" }),
    );
    await expect(listJobs()).rejects.toMatchObject({ retryAfterSeconds: 300 });
  });

  it("never reports a negative wait for a Retry-After date in the past", async () => {
    stubFetch(() =>
      apiError(429, "RATE", "Slow down.", { "Retry-After": "Thu, 03 Dec 2020 10:05:00 GMT" }),
    );
    await expect(listJobs()).rejects.toMatchObject({ retryAfterSeconds: 0 });
  });

  it("ignores an unreadable Retry-After", async () => {
    stubFetch(() => apiError(429, "RATE", "Slow down.", { "Retry-After": "soon" }));
    await expect(listJobs()).rejects.toMatchObject({ retryAfterSeconds: null });
  });

  it("raises NetworkError when the request cannot be sent", async () => {
    stubFetch(() => {
      throw new TypeError("Failed to fetch");
    });
    await expect(listJobs()).rejects.toBeInstanceOf(NetworkError);
  });

  it("raises NetworkError when a success response is not JSON", async () => {
    stubFetch(() => new Response("<html></html>", { status: 200 }));
    await expect(listJobs()).rejects.toBeInstanceOf(NetworkError);
  });
});

describe("listJobs", () => {
  it("returns the session's jobs", async () => {
    const fetchMock = stubFetch(() => json({ jobs: [{ job_id: JOB_ID }] }));
    await expect(listJobs()).resolves.toEqual([{ job_id: JOB_ID }]);
    expect(fetchMock.mock.calls[0]?.[0]).toBe("/api/jobs/");
  });
});

describe("getJob", () => {
  it("sends the tracking token as a bearer header", async () => {
    const fetchMock = stubFetch(() => json({ job_id: JOB_ID, status: "queued" }));
    await getJob(JOB_ID, TOKEN);
    expect(fetchMock.mock.calls[0]?.[0]).toBe(`/api/jobs/${JOB_ID}/`);
    expect(headersOf(fetchMock.mock.calls[0]?.[1] ?? {})).toEqual({
      Authorization: `Bearer ${TOKEN}`,
    });
  });

  it("relies on the session cookie when there is no token", async () => {
    const fetchMock = stubFetch(() => json({ job_id: JOB_ID, status: "queued" }));
    await getJob(JOB_ID, null);
    expect(fetchMock.mock.calls[0]?.[1]).toMatchObject({ credentials: "same-origin" });
    expect(fetchMock.mock.calls[0]?.[1]?.headers).toBeUndefined();
  });

  it("gives up on a request that never answers", async () => {
    const fetchMock = stubFetch(() => json({ job_id: JOB_ID, status: "queued" }));
    await getJob(JOB_ID, null);
    expect(fetchMock.mock.calls[0]?.[1]?.signal).toBeInstanceOf(AbortSignal);
  });
});

describe("downloadCaptions", () => {
  it("saves the VTT under the job ID and releases the object URL later", async () => {
    vi.useFakeTimers();
    const createObjectURL = vi.fn(() => "blob:captions");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL, revokeObjectURL }));
    const clicked: Array<{ href: string; download: string }> = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      clicked.push({ href: this.href, download: this.download });
    });
    const fetchMock = stubFetch(() => new Response("WEBVTT\n", { status: 200 }));

    await downloadCaptions(JOB_ID, TOKEN);

    expect(fetchMock.mock.calls[0]?.[0]).toBe(`/api/jobs/${JOB_ID}/result/`);
    expect(clicked).toEqual([{ href: "blob:captions", download: `${JOB_ID}.vtt` }]);
    expect(document.querySelector("a")).toBeNull();
    // Releasing it in the same tick cancels the download in Safari.
    expect(revokeObjectURL).not.toHaveBeenCalled();
    vi.runAllTimers();
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:captions");
  });

  it("reports 409 when the caption file is gone", async () => {
    stubFetch(() => apiError(409, "RESULT_NOT_AVAILABLE", "Captions are not available."));
    await expect(downloadCaptions(JOB_ID, null)).rejects.toMatchObject({ status: 409 });
  });

  it("raises NetworkError when the file body cannot be read", async () => {
    stubFetch(() => {
      const response = new Response("WEBVTT\n", { status: 200 });
      vi.spyOn(response, "blob").mockRejectedValue(new TypeError("aborted"));
      return response;
    });
    await expect(downloadCaptions(JOB_ID, null)).rejects.toBeInstanceOf(NetworkError);
  });
});

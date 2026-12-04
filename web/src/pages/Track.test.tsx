import { fireEvent, screen, within } from "@testing-library/react";

import type { JobDetail } from "../lib/api";
import { getToken } from "../lib/tokens";
import { POLL_INTERVAL_MS, RETRY_INTERVAL_MS } from "../lib/queries";
import {
  advance,
  apiError,
  detail,
  headersOf,
  JOB_ID,
  json,
  renderPage,
  stubFetch,
  summary,
  TOKEN,
  VIDEO_URL,
} from "../test-utils";
import { Track } from "./Track";

type Reply = () => Response | Promise<Response>;

interface Api {
  job: JobDetail | Reply;
  jobs?: unknown[] | Reply;
  result?: Reply;
}

function stubApi({ job, jobs = [], result }: Api) {
  return stubFetch((url) => {
    if (url === "/api/jobs/") return typeof jobs === "function" ? jobs() : json({ jobs });
    if (url === `/api/jobs/${JOB_ID}/`) return typeof job === "function" ? job() : json(job);
    if (url === `/api/jobs/${JOB_ID}/result/` && result) return result();
    throw new Error(`Unexpected request to ${url}`);
  });
}

function detailCalls(fetchMock: ReturnType<typeof stubFetch>) {
  return fetchMock.mock.calls.filter(([url]) => url === `/api/jobs/${JOB_ID}/`);
}

function openWithToken() {
  window.history.replaceState(null, "", `/jobs/${JOB_ID}#token=${TOKEN}`);
}

function currentStep() {
  const steps = within(screen.getByRole("list", { name: "Progress" })).getAllByRole("listitem");
  return steps.filter((step) => step.getAttribute("aria-current") === "step");
}

describe("Track: job states", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  it("shows a queued job opened from its tracking link", async () => {
    openWithToken();
    const fetchMock = stubApi({ job: detail("queued") });
    renderPage(<Track jobId={JOB_ID} />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading this job…");
    await advance(0);

    expect(screen.getByRole("heading", { name: "Waiting in line" })).toBeInTheDocument();
    expect(screen.getByText("Queued", { selector: ".badge" })).toBeInTheDocument();
    expect(screen.getByText(/^Checks automatically · Last checked \d/)).toBeInTheDocument();
    expect(currentStep()).toHaveLength(1);
    expect(currentStep()[0]).toHaveTextContent("QueuedWaiting");
    expect(screen.getByText("It’s safe to close this page.")).toBeInTheDocument();
    expect(screen.getByText(/with your tracking link below\./)).toBeInTheDocument();
    expect(screen.getByText(JOB_ID)).toBeInTheDocument();

    expect(headersOf(detailCalls(fetchMock)[0]?.[1] ?? {})).toEqual({
      Authorization: `Bearer ${TOKEN}`,
    });
    expect(screen.getByLabelText("Tracking link")).toHaveValue(
      `${window.location.origin}/jobs/${JOB_ID}#token=${TOKEN}`,
    );
    expect(getToken(JOB_ID)).toBe(TOKEN);
  });

  it("uses the session cookie and hides the link card when no token is known", async () => {
    const fetchMock = stubApi({ job: detail("processing") });
    renderPage(<Track jobId={JOB_ID} />);
    await advance(0);

    expect(screen.getByRole("heading", { name: "Creating your captions" })).toBeInTheDocument();
    expect(detailCalls(fetchMock)[0]?.[1]?.headers).toBeUndefined();
    expect(screen.queryByLabelText("Tracking link")).toBeNull();
    expect(
      screen.getByText(/Come back any time from your recent jobs on the home page\./),
    ).toBeInTheDocument();
    expect(getToken(JOB_ID)).toBeNull();
  });

  it("uses the token saved at submission when the link has none", async () => {
    localStorage.setItem("scribear.trackingTokens", JSON.stringify({ [JOB_ID]: TOKEN }));
    const fetchMock = stubApi({ job: detail("queued") });
    renderPage(<Track jobId={JOB_ID} />);
    await advance(0);
    expect(headersOf(detailCalls(fetchMock)[0]?.[1] ?? {}).Authorization).toBe(`Bearer ${TOKEN}`);
    expect(screen.getByLabelText("Tracking link")).toBeInTheDocument();
  });

  it("falls back to the saved token when the one in the link is wrong", async () => {
    window.history.replaceState(null, "", `/jobs/${JOB_ID}#token=mangled`);
    localStorage.setItem("scribear.trackingTokens", JSON.stringify({ [JOB_ID]: TOKEN }));
    const fetchMock = stubFetch((url, init) => {
      if (url === "/api/jobs/") return json({ jobs: [] });
      return headersOf(init).Authorization === `Bearer ${TOKEN}`
        ? json(detail("processing"))
        : apiError(403, "FORBIDDEN", "Missing or invalid tracking access for this job.");
    });
    renderPage(<Track jobId={JOB_ID} />);
    await advance(0);

    expect(screen.getByRole("heading", { name: "Creating your captions" })).toBeInTheDocument();
    expect(screen.getByLabelText("Tracking link")).toHaveValue(
      `${window.location.origin}/jobs/${JOB_ID}#token=${TOKEN}`,
    );
    // Later checks go straight to the token that worked.
    await advance(POLL_INTERVAL_MS);
    const sent = detailCalls(fetchMock).map(([, init]) => headersOf(init ?? {}).Authorization);
    expect(sent).toEqual(["Bearer mangled", `Bearer ${TOKEN}`, `Bearer ${TOKEN}`]);
  });

  it("falls back to the session cookie when no token works", async () => {
    window.history.replaceState(null, "", `/jobs/${JOB_ID}#token=mangled`);
    const fetchMock = stubFetch((url, init) => {
      if (url === "/api/jobs/") return json({ jobs: [] });
      if (url.endsWith("/result/")) return new Response("WEBVTT\n", { status: 200 });
      return headersOf(init).Authorization
        ? apiError(403, "FORBIDDEN", "Missing or invalid tracking access for this job.")
        : json(detail("completed"));
    });
    vi.stubGlobal(
      "URL",
      Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }),
    );
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    renderPage(<Track jobId={JOB_ID} />);
    await advance(0);

    expect(screen.getByRole("heading", { name: "Your captions are ready" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Tracking link")).toBeNull();
    expect(getToken(JOB_ID)).toBeNull();

    // The download uses the access that worked, not the bad token.
    fireEvent.click(screen.getByRole("button", { name: "Download captions (.vtt)" }));
    await advance(0);
    const result = fetchMock.mock.calls.find(([url]) => url.endsWith("/result/"));
    expect(result?.[1]?.headers).toBeUndefined();
  });

  it("shows the video link when the job is in this session's list", async () => {
    stubApi({ job: detail("queued"), jobs: [summary("queued")] });
    renderPage(<Track jobId={JOB_ID} />);
    await advance(0);
    expect(
      screen.getByRole("heading", { level: 1, name: "youtube.com/watch?v=dQw4w9WgXcQ" }),
    ).toBeInTheDocument();
    const link = screen.getByRole("link", { name: /Watch on YouTube/ });
    expect(link).toHaveAttribute("href", VIDEO_URL);
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveTextContent("(opens YouTube in a new tab)");
  });

  it.each<[string, unknown[] | Reply]>([
    ["the job is not in the session's list", [summary("queued", { job_id: "other" })]],
    ["the list cannot be loaded", () => new Response("oops", { status: 500 })],
  ])("falls back to a generic title when %s", async (_name, jobs) => {
    stubApi({ job: detail("queued"), jobs });
    renderPage(<Track jobId={JOB_ID} />);
    await advance(0);
    expect(screen.getByRole("heading", { level: 1, name: "YouTube video" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Watch on YouTube/ })).toBeNull();
  });

  it("follows a job from processing to completed, then stops checking", async () => {
    let calls = 0;
    const fetchMock = stubApi({
      job: () => {
        calls += 1;
        return json(detail(calls < 3 ? "processing" : "completed"));
      },
    });
    renderPage(<Track jobId={JOB_ID} />);
    await advance(0);
    expect(currentStep()[0]).toHaveTextContent("ProcessingIn progress");

    await advance(POLL_INTERVAL_MS);
    expect(screen.getByRole("heading", { name: "Creating your captions" })).toBeInTheDocument();
    await advance(POLL_INTERVAL_MS);
    expect(screen.getByRole("heading", { name: "Your captions are ready" })).toBeInTheDocument();
    expect(screen.getByText(/^Updated \d/)).toBeInTheDocument();
    expect(currentStep()[0]).toHaveTextContent("CompletedDone");
    expect(screen.queryByText("It’s safe to close this page.")).toBeNull();

    await advance(RETRY_INTERVAL_MS * 2);
    expect(detailCalls(fetchMock)).toHaveLength(3);
  });

  it("shows the server's reason for a failed job", async () => {
    stubApi({ job: detail("failed") });
    renderPage(<Track jobId={JOB_ID} />);
    await advance(0);
    expect(
      screen.getByRole("heading", { name: "We couldn’t caption this video" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Could not generate captions for this job.")).toBeInTheDocument();
    expect(currentStep()[0]).toHaveTextContent("ProcessingFailed");
    expect(screen.getByText("Not reached")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Try another video" })).toHaveAttribute("href", "/");
  });

  it("uses a general reason when a failed job has no error details", async () => {
    stubApi({ job: detail("failed", { error: null }) });
    renderPage(<Track jobId={JOB_ID} />);
    await advance(0);
    expect(screen.getByText("Caption processing failed.")).toBeInTheDocument();
  });
});

describe("Track: downloading", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubGlobal(
      "URL",
      Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }),
    );
  });

  it("downloads the caption file with the tracking token", async () => {
    openWithToken();
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);
    let finish: (response: Response) => void = () => undefined;
    const fetchMock = stubApi({
      job: detail("completed"),
      result: () => new Promise<Response>((resolve) => (finish = resolve)),
    });
    renderPage(<Track jobId={JOB_ID} />);
    await advance(0);

    const button = screen.getByRole("button", { name: "Download captions (.vtt)" });
    fireEvent.click(button);
    await advance(0);
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).toHaveTextContent("Downloading…");
    fireEvent.click(button);
    finish(new Response("WEBVTT\n", { status: 200 }));
    await advance(0);

    const results = fetchMock.mock.calls.filter(([url]) => url.endsWith("/result/"));
    expect(results).toHaveLength(1);
    expect(headersOf(results[0]?.[1] ?? {}).Authorization).toBe(`Bearer ${TOKEN}`);
    expect(click).toHaveBeenCalledTimes(1);
    expect(button).not.toHaveAttribute("aria-disabled");
    expect(button).toHaveTextContent("Download captions (.vtt)");
    expect(
      screen.getByText("WebVTT file. Upload it to YouTube, Canvas, Kaltura or your video player."),
    ).toBeInTheDocument();
  });

  it.each<[string, unknown[], string]>([
    ["with the video prefilled", [summary("completed")], `/?url=${encodeURIComponent(VIDEO_URL)}`],
    ["without a known video", [], "/"],
  ])("shows captions as expired %s when the file is gone", async (_name, jobs, href) => {
    stubApi({
      job: detail("completed"),
      jobs,
      result: () => apiError(409, "RESULT_NOT_AVAILABLE", "Captions are not available."),
    });
    renderPage(<Track jobId={JOB_ID} />);
    await advance(0);
    fireEvent.click(screen.getByRole("button", { name: "Download captions (.vtt)" }));
    await advance(0);

    expect(screen.getByRole("heading", { name: "Captions expired" })).toBeInTheDocument();
    expect(screen.getByText("Completed", { selector: ".badge" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Captions expired" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Download captions (.vtt)" })).toBeNull();
    expect(screen.getByRole("link", { name: "Submit this video again" })).toHaveAttribute(
      "href",
      href,
    );
  });

  it("reports a download that did not finish and allows another try", async () => {
    stubApi({
      job: detail("completed"),
      result: () => {
        throw new TypeError("Failed to fetch");
      },
    });
    renderPage(<Track jobId={JOB_ID} />);
    await advance(0);
    fireEvent.click(screen.getByRole("button", { name: "Download captions (.vtt)" }));
    await advance(0);
    expect(screen.getByRole("alert")).toHaveTextContent("The download didn’t finish.");
    expect(screen.getByRole("button", { name: "Download captions (.vtt)" })).toBeEnabled();
    expect(screen.getByRole("heading", { name: "Your captions are ready" })).toBeInTheDocument();
  });
});

describe("Track: unavailable jobs", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  // On 403 the page also tries the session cookie alone before giving up.
  it.each([
    [404, "JOB_NOT_FOUND", 1],
    [403, "FORBIDDEN", 2],
  ])("cannot open a job on %i and stops checking", async (status, code, attempts) => {
    openWithToken();
    const fetchMock = stubApi({ job: () => apiError(status, code, "No.") });
    renderPage(<Track jobId={JOB_ID} />);
    await advance(0);
    expect(screen.getByRole("heading", { name: "We can’t open this job" })).toBeInTheDocument();
    expect(screen.getByText(/including the part after \/jobs\/\./)).toBeInTheDocument();
    expect(screen.queryByLabelText("Tracking link")).toBeNull();
    expect(getToken(JOB_ID)).toBeNull();
    expect(screen.getByRole("link", { name: "Caption a video" })).toHaveAttribute("href", "/");
    expect(screen.getByRole("link", { name: "Caption another video" })).toBeInTheDocument();

    await advance(RETRY_INTERVAL_MS * 2);
    expect(detailCalls(fetchMock)).toHaveLength(attempts);
  });

  it("says the job has expired on 410", async () => {
    stubApi({ job: () => apiError(410, "JOB_EXPIRED", "Gone.") });
    renderPage(<Track jobId={JOB_ID} />);
    await advance(0);
    expect(
      screen.getByRole("heading", { name: "This job is no longer available" }),
    ).toBeInTheDocument();
  });

  it("does not ask the server about a malformed job ID", () => {
    const fetchMock = stubApi({ job: detail("queued") });
    renderPage(<Track jobId={null} />);
    expect(screen.getByRole("heading", { name: "We can’t open this job" })).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("Track: connection problems", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  it("never shows a connection problem as a failed job", async () => {
    let online = true;
    const fetchMock = stubApi({
      job: () => {
        if (!online) throw new TypeError("Failed to fetch");
        return json(detail("processing"));
      },
    });
    renderPage(<Track jobId={JOB_ID} />);
    await advance(0);
    expect(screen.queryByRole("alert")).toBeNull();

    online = false;
    await advance(POLL_INTERVAL_MS);
    const banner = screen.getByRole("alert");
    expect(banner).toHaveTextContent("Can’t check for updates right now");
    expect(banner).toHaveTextContent("Your job has not failed and is still being processed.");
    expect(banner).toHaveTextContent("We’ll try again automatically in 30 seconds.");
    expect(screen.getByText("Processing", { selector: ".badge" })).toBeInTheDocument();
    expect(screen.getByText(/^Last successful check \d/)).toBeInTheDocument();
    expect(screen.getByText(/^Last known status: processing\./)).toBeInTheDocument();
    expect(screen.getByText("It’s safe to close this page.")).toBeInTheDocument();

    // It waits the longer reconnect interval before trying again by itself.
    await advance(POLL_INTERVAL_MS);
    expect(detailCalls(fetchMock)).toHaveLength(2);

    online = true;
    fireEvent.click(within(banner).getByRole("button", { name: "Check now" }));
    await advance(0);
    expect(detailCalls(fetchMock)).toHaveLength(3);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByText(/^Checks automatically/)).toBeInTheDocument();
  });

  it("describes the last known status of a queued job", async () => {
    let calls = 0;
    stubApi({
      job: () => {
        calls += 1;
        if (calls > 1) return new Response("<html>Bad Gateway</html>", { status: 502 });
        return json(detail("queued"));
      },
    });
    renderPage(<Track jobId={JOB_ID} />);
    await advance(0);
    await advance(POLL_INTERVAL_MS);
    expect(screen.getByText(/^Last known status: queued\./)).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Your job has not failed");
  });

  it("retries by itself when the first check cannot reach the server", async () => {
    let calls = 0;
    stubApi({
      job: () => {
        calls += 1;
        if (calls === 1) return new Response("oops", { status: 500 });
        return json(detail("completed"));
      },
    });
    renderPage(<Track jobId={JOB_ID} />);
    await advance(0);
    const banner = screen.getByRole("alert");
    expect(banner).toHaveTextContent("Can’t check for updates right now");
    expect(banner).not.toHaveTextContent("Your job has not failed");
    expect(screen.queryByText("Loading this job…")).toBeNull();

    await advance(RETRY_INTERVAL_MS);
    expect(screen.getByRole("heading", { name: "Your captions are ready" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

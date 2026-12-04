import { fireEvent, screen, waitFor, within } from "@testing-library/react";

import { getToken } from "../lib/tokens";
import { POLL_INTERVAL_MS, RETRY_INTERVAL_MS } from "../lib/queries";
import {
  advance,
  apiError,
  headersOf,
  JOB_ID,
  json,
  OTHER_JOB_ID,
  renderPage,
  stubFetch,
  summary,
  TOKEN,
  VIDEO_URL,
} from "../test-utils";
import { Home, REDIRECT_DELAY_MS } from "./Home";

const ACCEPTED = {
  job_id: JOB_ID,
  status: "queued",
  tracking_url: `/jobs/${JOB_ID}#token=${TOKEN}`,
};

const INVALID_MESSAGE = "Enter a supported URL.";

type Reply = () => Response | Promise<Response>;

/** Serve the session, job list and submission endpoints. */
function stubApi({ jobs = [], submit }: { jobs?: unknown[] | Reply; submit?: Reply } = {}) {
  return stubFetch((url, init) => {
    if (url === "/api/session/") return new Response(null, { status: 204 });
    if (url === "/api/jobs/" && init.method === "POST") {
      return submit ? submit() : json(ACCEPTED, 202);
    }
    if (url === "/api/jobs/") return typeof jobs === "function" ? jobs() : json({ jobs });
    throw new Error(`Unexpected request to ${url}`);
  });
}

function posts(fetchMock: ReturnType<typeof stubFetch>) {
  return fetchMock.mock.calls.filter(
    ([url, init]) => url === "/api/jobs/" && init?.method === "POST",
  );
}

function submitUrl(value: string) {
  const field = screen.getByLabelText("YouTube video URL");
  fireEvent.change(field, { target: { value } });
  fireEvent.click(screen.getByRole("button", { name: "Generate captions" }));
  return field;
}

describe("Home: submitting", () => {
  it("explains what the page does and starts with a hint", async () => {
    stubApi();
    renderPage(<Home />);
    const field = screen.getByLabelText("YouTube video URL");
    expect(field).toHaveAttribute("type", "url");
    expect(field).toHaveAccessibleDescription(
      "One video per submission. Playlists and private videos aren’t supported.",
    );
    await screen.findByText("No jobs yet");
  });

  it("shows the server's reason when it rejects the link", async () => {
    stubApi({ submit: () => apiError(400, "INVALID_MEDIA_URL", INVALID_MESSAGE) });
    renderPage(<Home />);
    const field = submitUrl("https://vimeo.com/812345");

    expect(await screen.findByRole("alert")).toHaveTextContent(INVALID_MESSAGE);
    expect(field).toHaveAttribute("aria-invalid", "true");
    expect(field).toHaveAccessibleDescription(INVALID_MESSAGE);
    expect(field).toHaveFocus();
    expect(field).toHaveValue("https://vimeo.com/812345");
  });

  it("falls back to a general reason when the server gives none", async () => {
    stubApi({ submit: () => apiError(400, "INVALID_MEDIA_URL", "") });
    renderPage(<Home />);
    submitUrl("https://vimeo.com/812345");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Enter a supported public YouTube video URL.",
    );
  });

  it("clears the field error as soon as the link is edited", async () => {
    stubApi({ submit: () => apiError(400, "INVALID_MEDIA_URL", INVALID_MESSAGE) });
    renderPage(<Home />);
    const field = submitUrl("https://vimeo.com/812345");
    expect(await screen.findByRole("alert")).toBeInTheDocument();

    fireEvent.change(field, { target: { value: "https://vimeo.com/8123456" } });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(field).not.toHaveAttribute("aria-invalid");
    expect(field).toHaveAccessibleDescription(/One video per submission/);
    await screen.findByText("No jobs yet");
  });

  it("keeps a banner while the link is edited", async () => {
    stubApi({ submit: () => new Response("oops", { status: 500 }) });
    renderPage(<Home />);
    const field = submitUrl(VIDEO_URL);
    await screen.findByRole("alert");
    fireEvent.change(field, { target: { value: `${VIDEO_URL}&t=1` } });
    expect(screen.getByRole("alert")).toHaveTextContent("We couldn’t submit your video");
  });

  it("shows a job that was created even though its response was lost", async () => {
    let created = false;
    stubApi({
      jobs: () => json({ jobs: created ? [summary("queued")] : [] }),
      submit: () => {
        created = true;
        throw new TypeError("Failed to fetch");
      },
    });
    renderPage(<Home />);
    await screen.findByText("No jobs yet");
    submitUrl(VIDEO_URL);
    expect(await screen.findByRole("alert")).toHaveTextContent("We couldn’t submit your video");
    expect(await screen.findByRole("list", { name: "Recent jobs" })).toBeInTheDocument();
  });

  it("shows a busy state and ignores a second submit while sending", async () => {
    let finish: (response: Response) => void = () => undefined;
    const fetchMock = stubApi({
      submit: () => new Promise<Response>((resolve) => (finish = resolve)),
    });
    renderPage(<Home />);
    const field = submitUrl(VIDEO_URL);

    const button = await screen.findByRole("button", { name: "Submitting…" });
    expect(button).toHaveAttribute("aria-busy", "true");
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(field).toHaveAttribute("readonly");
    expect(
      screen.getByText("Submitting your video. This usually takes a few seconds."),
    ).toBeInTheDocument();

    fireEvent.click(button);
    await waitFor(() => {
      expect(posts(fetchMock)).toHaveLength(1);
    });
    finish(json(ACCEPTED, 202));
    expect(await screen.findByText("Job created")).toBeInTheDocument();
    expect(posts(fetchMock)).toHaveLength(1);
  });

  it("creates the job, saves its token and opens the tracking page", async () => {
    vi.useFakeTimers();
    const fetchMock = stubApi();
    renderPage(<Home />);
    submitUrl(`  ${VIDEO_URL}  `);
    await advance(0);

    expect(screen.getByRole("status")).toHaveTextContent("Job created");
    expect(screen.getByRole("link", { name: "Open it now" })).toHaveAttribute(
      "href",
      ACCEPTED.tracking_url,
    );
    const [post] = posts(fetchMock);
    expect(post?.[1]?.body).toBe(JSON.stringify({ media_url: VIDEO_URL }));
    expect(headersOf(post?.[1] ?? {})["Idempotency-Key"]).toMatch(/^[0-9a-f]{32}$/);
    expect(getToken(JOB_ID)).toBe(TOKEN);

    // A second press while the redirect is pending must not create another job.
    fireEvent.submit(screen.getByLabelText("YouTube video URL"));
    await advance(REDIRECT_DELAY_MS);
    expect(posts(fetchMock)).toHaveLength(1);
    expect(window.location.pathname).toBe(`/jobs/${JOB_ID}`);
    expect(window.location.hash).toBe(`#token=${TOKEN}`);
  });

  it("opens the tracking page at once from the banner link", async () => {
    stubApi();
    renderPage(<Home />);
    submitUrl(VIDEO_URL);
    fireEvent.click(await screen.findByRole("link", { name: "Open it now" }));
    expect(window.location.pathname).toBe(`/jobs/${JOB_ID}`);
  });

  it("does not redirect after the page is left", async () => {
    vi.useFakeTimers();
    stubApi();
    const view = renderPage(<Home />);
    submitUrl(VIDEO_URL);
    await advance(0);
    view.unmount();
    await advance(REDIRECT_DELAY_MS);
    expect(window.location.pathname).toBe("/");
  });

  it.each([
    ["accepted", () => json(ACCEPTED, 202)],
    ["rejected", () => new Response("oops", { status: 500 })],
  ])("stays on the page the user moved to when a slow submit is %s", async (_name, reply) => {
    vi.useFakeTimers();
    let finish: (response: Response) => void = () => undefined;
    stubApi({ submit: () => new Promise<Response>((resolve) => (finish = resolve)) });
    const view = renderPage(<Home />);
    submitUrl(VIDEO_URL);
    await advance(0);

    view.unmount();
    window.history.replaceState(null, "", "/somewhere-else");
    finish(reply());
    await advance(REDIRECT_DELAY_MS * 2);
    expect(window.location.pathname).toBe("/somewhere-else");
  });

  it("accepts a job whose tracking link has no token", async () => {
    stubApi({ submit: () => json({ ...ACCEPTED, tracking_url: `/jobs/${JOB_ID}` }, 202) });
    renderPage(<Home />);
    submitUrl(VIDEO_URL);
    expect(await screen.findByText("Job created")).toBeInTheDocument();
    expect(getToken(JOB_ID)).toBeNull();
  });

  it("falls back to a general message when too many jobs are unfinished", async () => {
    stubApi({ submit: () => apiError(429, "TOO_MANY_UNFINISHED_JOBS", "") });
    renderPage(<Home />);
    submitUrl(VIDEO_URL);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Wait for one of your videos to finish before submitting another.",
    );
  });

  it("shows the server's message when too many jobs are unfinished", async () => {
    stubApi({
      submit: () =>
        apiError(429, "TOO_MANY_UNFINISHED_JOBS", "Too many active jobs for this browser session."),
    });
    renderPage(<Home />);
    submitUrl(VIDEO_URL);
    const banner = await screen.findByRole("alert");
    expect(banner).toHaveTextContent("Too many videos in progress");
    expect(banner).toHaveTextContent(
      "Too many active jobs for this browser session. Your link was not submitted.",
    );
  });

  it.each([502, 503, 504])("says the service is busy on %i", async (status) => {
    stubApi({ submit: () => new Response("<html></html>", { status }) });
    renderPage(<Home />);
    submitUrl(VIDEO_URL);
    expect(await screen.findByRole("alert")).toHaveTextContent("The service is busy right now");
  });

  it.each([
    ["another 400", () => apiError(400, "INVALID_JSON", "Bad body.")],
    ["a CSRF failure", () => apiError(403, "CSRF_FAILED", "Missing CSRF token.")],
    ["a server error", () => new Response("oops", { status: 500 })],
  ])("shows a general error for %s", async (_name, submit) => {
    stubApi({ submit });
    renderPage(<Home />);
    submitUrl(VIDEO_URL);
    expect(await screen.findByRole("alert")).toHaveTextContent("We couldn’t submit your video");
  });

  it("reuses the key when the same link is retried after a lost response", async () => {
    let attempts = 0;
    const fetchMock = stubApi({
      submit: () => {
        attempts += 1;
        if (attempts === 1) throw new TypeError("Failed to fetch");
        return json(ACCEPTED, 202);
      },
    });
    renderPage(<Home />);
    submitUrl(VIDEO_URL);
    expect(await screen.findByRole("alert")).toHaveTextContent("We couldn’t submit your video");

    fireEvent.click(screen.getByRole("button", { name: "Generate captions" }));
    expect(await screen.findByText("Job created")).toBeInTheDocument();
    const keys = posts(fetchMock).map(([, init]) => headersOf(init ?? {})["Idempotency-Key"]);
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBe(keys[1]);
  });

  it("uses a new key for a different link", async () => {
    const fetchMock = stubApi({ submit: () => new Response("oops", { status: 500 }) });
    renderPage(<Home />);
    submitUrl(VIDEO_URL);
    await screen.findByRole("alert");
    submitUrl("https://youtu.be/9bZkp7q19f0");
    await waitFor(() => {
      expect(posts(fetchMock)).toHaveLength(2);
    });
    const keys = posts(fetchMock).map(([, init]) => headersOf(init ?? {})["Idempotency-Key"]);
    expect(keys[0]).not.toBe(keys[1]);
  });

  it("starts with the link passed in the address", async () => {
    window.history.replaceState(null, "", `/?url=${encodeURIComponent(VIDEO_URL)}`);
    stubApi();
    renderPage(<Home />);
    expect(screen.getByLabelText("YouTube video URL")).toHaveValue(VIDEO_URL);
    await screen.findByText("No jobs yet");
  });
});

describe("Home: recent jobs", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "URL",
      Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined }),
    );
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  });

  it("lists each job with its status, time and link", async () => {
    localStorage.setItem("scribear.trackingTokens", JSON.stringify({ [JOB_ID]: TOKEN }));
    stubApi({
      jobs: [
        summary("queued"),
        summary("failed", {
          job_id: OTHER_JOB_ID,
          media_url: "https://www.youtube.com/watch?v=9bZkp7q19f0",
        }),
      ],
    });
    renderPage(<Home />);

    const rows = within(await screen.findByRole("list", { name: "Recent jobs" })).getAllByRole(
      "listitem",
    );
    expect(rows).toHaveLength(2);
    const [queued, failed] = rows as [HTMLElement, HTMLElement];
    expect(within(queued).getByRole("link")).toHaveTextContent("youtube.com/watch?v=dQw4w9WgXcQ");
    expect(within(queued).getByRole("link")).toHaveAttribute(
      "href",
      `/jobs/${JOB_ID}#token=${TOKEN}`,
    );
    expect(within(queued).getByText("Queued")).toBeInTheDocument();
    expect(within(queued).getByText("Submitted just now")).toBeInTheDocument();
    expect(within(queued).queryByRole("button")).toBeNull();

    expect(within(failed).getByRole("link")).toHaveAttribute("href", `/jobs/${OTHER_JOB_ID}`);
    expect(within(failed).getByText("Failed")).toBeInTheDocument();
    expect(
      within(failed).getByText("Could not generate captions for this job."),
    ).toBeInTheDocument();
    expect(within(failed).queryByRole("button")).toBeNull();
  });

  it("omits the reason when a failed job has no error details", async () => {
    stubApi({ jobs: [summary("failed", { error: null })] });
    renderPage(<Home />);
    const row = within(await screen.findByRole("list", { name: "Recent jobs" }));
    expect(row.getByText("Failed")).toBeInTheDocument();
    expect(row.queryByText("Could not generate captions for this job.")).toBeNull();
  });

  it("downloads captions for a completed job using the session cookie", async () => {
    const fetchMock = stubFetch((url) =>
      url.endsWith("/result/")
        ? new Response("WEBVTT\n", { status: 200 })
        : json({ jobs: [summary("completed")] }),
    );
    renderPage(<Home />);
    fireEvent.click(await screen.findByRole("button", { name: /Download \.vtt/ }));
    await waitFor(() => {
      expect(fetchMock.mock.calls.some(([url]) => url === `/api/jobs/${JOB_ID}/result/`)).toBe(
        true,
      );
    });
    const call = fetchMock.mock.calls.find(([url]) => url.endsWith("/result/"));
    expect(call?.[1]?.headers).toBeUndefined();
    expect(screen.getByRole("button", { name: /Download \.vtt/ })).toBeInTheDocument();
    expect(screen.queryByText("Download failed. Try again.")).toBeNull();
  });

  it("downloads once when the button is double-clicked", async () => {
    let finish: (response: Response) => void = () => undefined;
    const fetchMock = stubFetch((url) =>
      url.endsWith("/result/")
        ? new Promise<Response>((resolve) => (finish = resolve))
        : json({ jobs: [summary("completed")] }),
    );
    renderPage(<Home />);
    // Spying again returns the spy the describe block set up.
    const saveFile = vi.spyOn(HTMLAnchorElement.prototype, "click");
    const button = await screen.findByRole("button", { name: /Download \.vtt/ });
    fireEvent.click(button);
    fireEvent.click(button);
    const results = () => fetchMock.mock.calls.filter(([url]) => url.endsWith("/result/"));
    await waitFor(() => {
      expect(results()).toHaveLength(1);
    });

    finish(new Response("WEBVTT\n", { status: 200 }));
    await waitFor(() => {
      expect(saveFile).toHaveBeenCalledTimes(1);
    });
    fireEvent.click(button);
    await waitFor(() => {
      expect(results()).toHaveLength(2);
    });
  });

  it("keeps the submitted time current while the page stays open", async () => {
    vi.useFakeTimers();
    stubApi({ jobs: [summary("completed")] });
    renderPage(<Home />);
    await advance(0);
    expect(screen.getByText("Submitted just now")).toBeInTheDocument();
    await advance(6 * 60_000);
    expect(screen.getByText("Submitted 6 min ago")).toBeInTheDocument();
  });

  it("marks captions as expired when the file is gone", async () => {
    stubFetch((url) =>
      url.endsWith("/result/")
        ? apiError(409, "RESULT_NOT_AVAILABLE", "Captions are not available for this job.")
        : json({ jobs: [summary("completed")] }),
    );
    renderPage(<Home />);
    fireEvent.click(await screen.findByRole("button", { name: /Download \.vtt/ }));
    expect(await screen.findByRole("button", { name: "Captions expired" })).toBeDisabled();
    expect(screen.queryByRole("button", { name: /Download \.vtt/ })).toBeNull();
  });

  it("lets the user retry a download that failed, then clears the message", async () => {
    let attempts = 0;
    stubFetch((url) => {
      if (!url.endsWith("/result/")) return json({ jobs: [summary("completed")] });
      attempts += 1;
      if (attempts === 1) throw new TypeError("Failed to fetch");
      return new Response("WEBVTT\n", { status: 200 });
    });
    renderPage(<Home />);
    fireEvent.click(await screen.findByRole("button", { name: /Download \.vtt/ }));
    expect(await screen.findByText("Download failed. Try again.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Download \.vtt/ }));
    await waitFor(() => {
      expect(screen.queryByText("Download failed. Try again.")).toBeNull();
    });
  });

  it("refreshes while a job is unfinished and stops when all are done", async () => {
    vi.useFakeTimers();
    let calls = 0;
    stubApi({
      jobs: () => {
        calls += 1;
        return json({ jobs: [summary(calls === 1 ? "processing" : "completed")] });
      },
    });
    renderPage(<Home />);
    await advance(0);
    expect(screen.getByText("Processing")).toBeInTheDocument();

    await advance(POLL_INTERVAL_MS);
    expect(screen.getByText("Completed")).toBeInTheDocument();
    await advance(POLL_INTERVAL_MS * 10);
    expect(calls).toBe(2);
  });

  it("says so when the list cannot be loaded, then shows it once it can", async () => {
    vi.useFakeTimers();
    let calls = 0;
    stubApi({
      jobs: () => {
        calls += 1;
        if (calls === 1) throw new TypeError("Failed to fetch");
        return json({ jobs: [] });
      },
    });
    renderPage(<Home />);
    await advance(0);
    expect(
      screen.getByText("Can’t load your recent jobs right now. We’ll try again automatically."),
    ).toBeInTheDocument();
    expect(screen.queryByText("No jobs yet")).toBeNull();

    await advance(RETRY_INTERVAL_MS);
    expect(screen.getByText("No jobs yet")).toBeInTheDocument();
  });

  it("keeps the last list when a later refresh fails", async () => {
    vi.useFakeTimers();
    let calls = 0;
    stubApi({
      jobs: () => {
        calls += 1;
        if (calls > 1) throw new TypeError("Failed to fetch");
        return json({ jobs: [summary("processing")] });
      },
    });
    renderPage(<Home />);
    await advance(0);
    await advance(POLL_INTERVAL_MS);
    expect(screen.getByText("Processing")).toBeInTheDocument();
    expect(screen.queryByText(/Can’t load your recent jobs/)).toBeNull();
    expect(
      screen.getByText("Can’t refresh these statuses right now. We’ll try again automatically."),
    ).toBeInTheDocument();
  });
});

import { act, fireEvent, screen } from "@testing-library/react";

import { apiError, detail, JOB_ID, json, renderApp, stubFetch, TOKEN } from "./test-utils";

function stubMatchMedia(prefersDark: boolean) {
  vi.stubGlobal(
    "matchMedia",
    vi.fn(() => ({ matches: prefersDark })),
  );
}

describe("App routing", () => {
  beforeEach(() => {
    stubFetch((url) => (url === "/api/jobs/" ? json({ jobs: [] }) : json(detail("queued"))));
  });

  it("shows Home at the root", async () => {
    renderApp();
    expect(screen.getByRole("heading", { name: "Caption a YouTube video" })).toBeInTheDocument();
    expect(await screen.findByText("No jobs yet")).toBeInTheDocument();
    expect(document.title).toBe("ScribeAR Captions");
  });

  it("shows the tracking page for a job link", async () => {
    window.history.replaceState(null, "", `/jobs/${JOB_ID}`);
    renderApp();
    expect(await screen.findByRole("heading", { name: "Waiting in line" })).toBeInTheDocument();
    expect(document.title).toBe("Job status · ScribeAR Captions");
  });

  it("does not look up a malformed job ID", () => {
    const fetchMock = stubFetch(() => json({ jobs: [] }));
    window.history.replaceState(null, "", "/jobs/not-a-job");
    renderApp();
    expect(screen.getByRole("heading", { name: "We can’t open this job" })).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalledWith("/api/jobs/not-a-job/", expect.anything());
  });

  it("accepts a job ID in capitals", async () => {
    window.history.replaceState(null, "", `/jobs/${JOB_ID.toUpperCase()}`);
    renderApp();
    expect(await screen.findByRole("heading", { name: "Waiting in line" })).toBeInTheDocument();
  });

  it("shows a not-found card for an unknown address", () => {
    window.history.replaceState(null, "", "/about");
    renderApp();
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();
    expect(document.title).toBe("Page not found · ScribeAR Captions");
    expect(screen.getByRole("link", { name: "Caption a video" })).toHaveAttribute("href", "/");
  });

  it("returns home from the wordmark", async () => {
    window.history.replaceState(null, "", "/about");
    renderApp();
    fireEvent.click(screen.getByRole("link", { name: "ScribeAR Captions, home" }));
    expect(await screen.findByText("No jobs yet")).toBeInTheDocument();
  });

  it("swaps pages when the address changes and moves focus to the new page", async () => {
    const { router } = renderApp();
    await screen.findByText("No jobs yet");
    expect(document.body).toHaveFocus();
    await act(() => router.navigate(`/jobs/${JOB_ID}`));
    expect(await screen.findByRole("heading", { name: "Waiting in line" })).toBeInTheDocument();
    expect(screen.getByRole("main")).toHaveFocus();
  });

  it("opens the job when the full link is pasted over a link without its token", async () => {
    const fetchMock = stubFetch((url, init) => {
      if (url === "/api/jobs/") return json({ jobs: [] });
      return (init.headers as Record<string, string> | undefined)?.Authorization ===
        `Bearer ${TOKEN}`
        ? json(detail("queued"))
        : apiError(403, "FORBIDDEN", "Missing or invalid tracking access for this job.");
    });
    window.history.replaceState(null, "", `/jobs/${JOB_ID}`);
    renderApp();
    expect(await screen.findByRole("heading", { name: "We can’t open this job" })).toBeVisible();

    // Changing only the fragment does not reload the page. The browser reports
    // it with a popstate event.
    act(() => {
      window.history.pushState(null, "", `/jobs/${JOB_ID}#token=${TOKEN}`);
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    expect(await screen.findByRole("heading", { name: "Waiting in line" })).toBeVisible();
    expect(screen.getByRole("main")).toHaveFocus();
    expect(fetchMock).toHaveBeenCalled();
  });
});

describe("theme", () => {
  beforeEach(() => {
    window.history.replaceState(null, "", "/about");
  });

  it("defaults to light and toggles to dark, remembering the choice", () => {
    renderApp();
    expect(document.documentElement.dataset.theme).toBe("light");
    const toggle = screen.getByRole("button", { name: "Dark theme" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(toggle);
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(screen.getByRole("button", { name: "Light theme" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(localStorage.getItem("scribear.theme")).toBe("dark");

    fireEvent.click(screen.getByRole("button", { name: "Light theme" }));
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(localStorage.getItem("scribear.theme")).toBe("light");
  });

  it("follows the system preference on a first visit", () => {
    stubMatchMedia(true);
    renderApp();
    expect(document.documentElement.dataset.theme).toBe("dark");
  });

  it("prefers a saved choice over the system preference", () => {
    stubMatchMedia(true);
    localStorage.setItem("scribear.theme", "light");
    renderApp();
    expect(document.documentElement.dataset.theme).toBe("light");
  });

  it("ignores an unknown saved value", () => {
    stubMatchMedia(false);
    localStorage.setItem("scribear.theme", "sepia");
    renderApp();
    expect(document.documentElement.dataset.theme).toBe("light");
  });

  it("still works when storage is blocked", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    renderApp();
    fireEvent.click(screen.getByRole("button", { name: "Dark theme" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
  });
});

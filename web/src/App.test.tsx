import { act, fireEvent, render, screen } from "@testing-library/react";

import { App } from "./App";
import { navigate } from "./lib/router";
import { apiError, detail, JOB_ID, json, stubFetch, TOKEN } from "./test-utils";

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
    render(<App />);
    expect(screen.getByRole("heading", { name: "Caption a YouTube video" })).toBeInTheDocument();
    expect(await screen.findByText("No jobs yet")).toBeInTheDocument();
    expect(document.title).toBe("ScribeAR Captions");
  });

  it("shows the tracking page for a job link", async () => {
    window.history.replaceState(null, "", `/jobs/${JOB_ID}`);
    render(<App />);
    expect(await screen.findByRole("heading", { name: "Waiting in line" })).toBeInTheDocument();
    expect(document.title).toBe("Job status · ScribeAR Captions");
  });

  it("shows a not-found card for an unknown address", () => {
    window.history.replaceState(null, "", "/about");
    render(<App />);
    expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();
    expect(document.title).toBe("Page not found · ScribeAR Captions");
    expect(screen.getByRole("link", { name: "Caption a video" })).toHaveAttribute("href", "/");
  });

  it("returns home from the wordmark", async () => {
    window.history.replaceState(null, "", "/about");
    render(<App />);
    fireEvent.click(screen.getByRole("link", { name: "ScribeAR Captions, home" }));
    expect(await screen.findByText("No jobs yet")).toBeInTheDocument();
  });

  it("swaps pages when the address changes and moves focus to the new page", async () => {
    render(<App />);
    await screen.findByText("No jobs yet");
    expect(document.body).toHaveFocus();
    act(() => navigate(`/jobs/${JOB_ID}`));
    expect(await screen.findByRole("heading", { name: "Waiting in line" })).toBeInTheDocument();
    expect(screen.getByRole("main")).toHaveFocus();
  });

  it("opens the job when the full link is pasted over a link without its token", async () => {
    const fetchMock = stubFetch((url, init) => {
      if (url === "/api/jobs/") return json({ jobs: [] });
      return (init.headers as Record<string, string> | undefined)?.Authorization === `Bearer ${TOKEN}`
        ? json(detail("queued"))
        : apiError(403, "FORBIDDEN", "Missing or invalid tracking access for this job.");
    });
    window.history.replaceState(null, "", `/jobs/${JOB_ID}`);
    render(<App />);
    expect(await screen.findByRole("heading", { name: "We can’t open this job" })).toBeVisible();

    // Changing only the fragment does not reload the page.
    act(() => {
      window.history.replaceState(null, "", `/jobs/${JOB_ID}#token=${TOKEN}`);
      window.dispatchEvent(new HashChangeEvent("hashchange"));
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
    render(<App />);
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
    render(<App />);
    expect(document.documentElement.dataset.theme).toBe("dark");
  });

  it("prefers a saved choice over the system preference", () => {
    stubMatchMedia(true);
    localStorage.setItem("scribear.theme", "light");
    render(<App />);
    expect(document.documentElement.dataset.theme).toBe("light");
  });

  it("ignores an unknown saved value", () => {
    stubMatchMedia(false);
    localStorage.setItem("scribear.theme", "sepia");
    render(<App />);
    expect(document.documentElement.dataset.theme).toBe("light");
  });

  it("still works when storage is blocked", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "Dark theme" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
  });
});

import "@testing-library/jest-dom/vitest";
import { notifyManager } from "@tanstack/react-query";
import { cleanup } from "@testing-library/react";

// TanStack Query hands results to React on a zero-delay timer. Under fake
// timers that timer only runs on the next advance, so hand them over at once.
notifyManager.setScheduler(queueMicrotask);

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  localStorage.clear();
  document.cookie = "csrftoken=; Max-Age=0; path=/";
  delete document.documentElement.dataset.theme;
  window.history.replaceState(null, "", "/");
});

// jsdom has no layout, so it does not implement scrolling.
window.scrollTo = () => undefined;

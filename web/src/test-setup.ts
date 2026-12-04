import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";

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

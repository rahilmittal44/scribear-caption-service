import { act, fireEvent, render, screen } from "@testing-library/react";

import { JOB_ID } from "../test-utils";
import { Link, matchRoute, navigate, usePathname } from "./router";

describe("matchRoute", () => {
  it.each(["/", "/index.html"])("serves home at %s", (path) => {
    expect(matchRoute(path)).toEqual({ page: "home" });
  });

  it.each([`/jobs/${JOB_ID}`, `/jobs/${JOB_ID}/`, `/jobs/${JOB_ID.toUpperCase()}`])(
    "opens the tracking page at %s",
    (path) => {
      expect(matchRoute(path)).toEqual({ page: "track", jobId: JOB_ID });
    },
  );

  it("opens the tracking page without a job for a malformed ID", () => {
    expect(matchRoute("/jobs/J7Q2-M4KX")).toEqual({ page: "track", jobId: null });
  });

  it.each(["/jobs", "/jobs/", `/jobs/${JOB_ID}/extra`, "/about"])("has no page at %s", (path) => {
    expect(matchRoute(path)).toEqual({ page: "notfound" });
  });
});

function Where() {
  return <span data-testid="path">{usePathname()}</span>;
}

describe("navigation", () => {
  it("updates subscribers on navigate and on the back button", () => {
    render(<Where />);
    act(() => navigate("/jobs/abc#token=t"));
    expect(screen.getByTestId("path")).toHaveTextContent("/jobs/abc");
    expect(window.location.hash).toBe("#token=t");

    act(() => {
      window.history.replaceState(null, "", "/");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    expect(screen.getByTestId("path")).toHaveTextContent("/");
  });

  it("follows a plain click without reloading", () => {
    const onClick = vi.fn();
    render(
      <>
        <Where />
        <Link to="/about" onClick={onClick}>
          About
        </Link>
      </>,
    );
    const link = screen.getByRole("link", { name: "About" });
    expect(link).toHaveAttribute("href", "/about");
    fireEvent.click(link);
    expect(onClick).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("path")).toHaveTextContent("/about");
  });

  it.each([{ metaKey: true }, { ctrlKey: true }, { shiftKey: true }, { altKey: true }, { button: 1 }])(
    "leaves a modified click %j to the browser",
    (modifier) => {
      render(
        <>
          <Where />
          <Link to="/about">About</Link>
        </>,
      );
      const link = screen.getByRole("link", { name: "About" });
      link.addEventListener("click", (event) => event.preventDefault());
      fireEvent.click(link, modifier);
      expect(screen.getByTestId("path")).toHaveTextContent("/");
    },
  );

  it("does nothing when a click handler already cancelled the event", () => {
    render(
      <>
        <Where />
        <Link to="/about" onClick={(event) => event.preventDefault()}>
          About
        </Link>
      </>,
    );
    fireEvent.click(screen.getByRole("link", { name: "About" }));
    expect(screen.getByTestId("path")).toHaveTextContent("/");
  });
});

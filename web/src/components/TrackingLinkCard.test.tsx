import { fireEvent, render, screen } from "@testing-library/react";

import { advance } from "../test-utils";
import { TrackingLinkCard } from "./TrackingLinkCard";

const URL_VALUE = "http://localhost/jobs/abc#token=t";

function stubClipboard(writeText: (text: string) => Promise<void>) {
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
}

describe("TrackingLinkCard", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    Reflect.deleteProperty(navigator, "clipboard");
    Reflect.deleteProperty(document, "execCommand");
  });

  it("shows the link in a read-only, labelled field", () => {
    render(<TrackingLinkCard url={URL_VALUE} />);
    const field = screen.getByLabelText("Tracking link");
    expect(field).toHaveValue(URL_VALUE);
    expect(field).toHaveAttribute("readonly");
  });

  it("copies the link, confirms it, then resets", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    stubClipboard(writeText);
    render(<TrackingLinkCard url={URL_VALUE} />);

    fireEvent.click(screen.getByRole("button", { name: "Copy tracking link" }));
    await advance(0);
    expect(writeText).toHaveBeenCalledWith(URL_VALUE);
    expect(screen.getByRole("button", { name: "Link copied" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Tracking link copied to the clipboard.");

    await advance(2_000);
    expect(screen.getByRole("button", { name: "Copy tracking link" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
    expect(screen.getByRole("status")).toHaveClass("visually-hidden");
  });

  it("falls back to selecting the field when the Clipboard API is unavailable", async () => {
    const execCommand = vi.fn(() => true);
    Object.defineProperty(document, "execCommand", { configurable: true, value: execCommand });
    render(<TrackingLinkCard url={URL_VALUE} />);

    fireEvent.click(screen.getByRole("button", { name: "Copy tracking link" }));
    await advance(0);
    expect(execCommand).toHaveBeenCalledWith("copy");
    // Selecting the field moved focus there; it returns to the button.
    expect(screen.getByRole("button", { name: "Link copied" })).toHaveFocus();
  });

  it("does not claim success when copying is refused", async () => {
    stubClipboard(() => Promise.reject(new Error("denied")));
    Object.defineProperty(document, "execCommand", { configurable: true, value: () => false });
    render(<TrackingLinkCard url={URL_VALUE} />);

    fireEvent.click(screen.getByRole("button", { name: "Copy tracking link" }));
    await advance(0);
    expect(screen.queryByRole("button", { name: "Link copied" })).toBeNull();
  });

  it("selects the link and says so when no copy method works", async () => {
    render(<TrackingLinkCard url={URL_VALUE} />);
    const field = screen.getByLabelText<HTMLInputElement>("Tracking link");
    fireEvent.click(screen.getByRole("button", { name: "Copy tracking link" }));
    await advance(0);

    expect(screen.queryByRole("button", { name: "Link copied" })).toBeNull();
    const notice = screen.getByRole("status");
    expect(notice).toHaveTextContent("Couldn’t copy the link. It is selected");
    expect(notice).not.toHaveClass("visually-hidden");
    expect(field.selectionStart).toBe(0);
    expect(field.selectionEnd).toBe(URL_VALUE.length);

    // The notice stays until copying works.
    await advance(10_000);
    expect(notice).toHaveTextContent("Couldn’t copy the link.");
    stubClipboard(() => Promise.resolve());
    fireEvent.click(screen.getByRole("button", { name: "Copy tracking link" }));
    await advance(0);
    expect(screen.getByRole("status")).toHaveTextContent("Tracking link copied to the clipboard.");
  });

  it("clears its timer when removed", async () => {
    stubClipboard(() => Promise.resolve());
    const view = render(<TrackingLinkCard url={URL_VALUE} />);
    fireEvent.click(screen.getByRole("button", { name: "Copy tracking link" }));
    await advance(0);
    view.unmount();
    expect(vi.getTimerCount()).toBe(0);
  });
});

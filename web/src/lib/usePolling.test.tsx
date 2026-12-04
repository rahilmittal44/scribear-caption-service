import { act, render, screen } from "@testing-library/react";

import { advance } from "../test-utils";
import { POLL_INTERVAL_MS, RETRY_INTERVAL_MS, usePolling } from "./usePolling";

const keepGoing = (more: boolean) => more;

function Probe({
  check,
  apply = keepGoing,
}: {
  check: () => Promise<boolean>;
  apply?: (more: boolean) => boolean;
}) {
  const polling = usePolling(check, apply);
  return (
    <div>
      <span data-testid="failing">{String(polling.failing)}</span>
      <span data-testid="checked">{polling.lastCheckedAt ? "yes" : "no"}</span>
      <button type="button" onClick={polling.checkNow}>
        Check now
      </button>
    </div>
  );
}

describe("usePolling", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  it("keeps checking while the check asks for more", async () => {
    const check = vi.fn().mockResolvedValue(true);
    render(<Probe check={check} />);
    await advance(0);
    expect(check).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("checked")).toHaveTextContent("yes");

    await advance(POLL_INTERVAL_MS - 1);
    expect(check).toHaveBeenCalledTimes(1);
    await advance(1);
    expect(check).toHaveBeenCalledTimes(2);
  });

  it("stops once the check reports nothing more to wait for", async () => {
    const check = vi.fn().mockResolvedValue(false);
    render(<Probe check={check} />);
    await advance(RETRY_INTERVAL_MS * 2);
    expect(check).toHaveBeenCalledTimes(1);
  });

  it("retries a failed check at the slower interval and recovers", async () => {
    const check = vi
      .fn<() => Promise<boolean>>()
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValue(false);
    render(<Probe check={check} />);
    await advance(0);
    expect(screen.getByTestId("failing")).toHaveTextContent("true");
    expect(screen.getByTestId("checked")).toHaveTextContent("no");

    await advance(POLL_INTERVAL_MS);
    expect(check).toHaveBeenCalledTimes(1);
    await advance(RETRY_INTERVAL_MS - POLL_INTERVAL_MS);
    expect(check).toHaveBeenCalledTimes(2);
    expect(screen.getByTestId("failing")).toHaveTextContent("false");
  });

  it("checks immediately on request and cancels the scheduled retry", async () => {
    const check = vi
      .fn<() => Promise<boolean>>()
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValue(false);
    render(<Probe check={check} />);
    await advance(0);

    act(() => screen.getByRole("button").click());
    await advance(0);
    expect(check).toHaveBeenCalledTimes(2);
    await advance(RETRY_INTERVAL_MS);
    expect(check).toHaveBeenCalledTimes(2);
  });

  it("uses the newest check function without restarting the timer", async () => {
    const first = vi.fn().mockResolvedValue(true);
    const second = vi.fn().mockResolvedValue(false);
    const view = render(<Probe check={first} />);
    await advance(0);
    view.rerender(<Probe check={second} />);
    await advance(POLL_INTERVAL_MS);
    expect(first).toHaveBeenCalledTimes(1);
    expect(second).toHaveBeenCalledTimes(1);
  });

  it("drops the answer to a check that was replaced by a newer one", async () => {
    let finishSlow: (value: boolean) => void = () => undefined;
    const check = vi
      .fn<() => Promise<boolean>>()
      .mockRejectedValueOnce(new Error("offline"))
      .mockImplementationOnce(() => new Promise<boolean>((done) => (finishSlow = done)))
      .mockResolvedValue(false);
    const apply = vi.fn(keepGoing);
    render(<Probe check={check} apply={apply} />);
    await advance(0);

    // The automatic retry is still waiting for its answer when the user asks again.
    await advance(RETRY_INTERVAL_MS);
    act(() => screen.getByRole("button").click());
    await advance(0);
    expect(apply).toHaveBeenCalledTimes(1);

    finishSlow(true);
    await advance(POLL_INTERVAL_MS);
    expect(apply).toHaveBeenCalledTimes(1);
    expect(check).toHaveBeenCalledTimes(3);
  });

  it("ignores a result or failure that arrives after unmount", async () => {
    let resolve: (value: boolean) => void = () => undefined;
    let reject: (reason: Error) => void = () => undefined;
    const slowSuccess = vi.fn(() => new Promise<boolean>((done) => (resolve = done)));
    const slowFailure = vi.fn(() => new Promise<boolean>((_, fail) => (reject = fail)));

    const first = render(<Probe check={slowSuccess} />);
    first.unmount();
    resolve(true);
    const second = render(<Probe check={slowFailure} />);
    second.unmount();
    reject(new Error("offline"));

    await advance(RETRY_INTERVAL_MS);
    expect(slowSuccess).toHaveBeenCalledTimes(1);
    expect(slowFailure).toHaveBeenCalledTimes(1);
  });
});

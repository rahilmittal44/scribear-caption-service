import type { JobStatus } from "./api";
import { TRACK_COPY, trackSteps } from "./jobView";

const subs = (view: JobStatus) => trackSteps(view).map((step) => step.sub);
const current = (view: JobStatus) =>
  trackSteps(view)
    .filter((step) => step.current)
    .map((step) => step.label);

describe("trackSteps", () => {
  it("always shows the three stages in order", () => {
    expect(trackSteps("queued").map((step) => step.label)).toEqual([
      "Queued",
      "Processing",
      "Completed",
    ]);
  });

  it.each<[JobStatus, string[], string]>([
    ["queued", ["Waiting", "Not started", "Not started"], "Queued"],
    ["processing", ["Done", "In progress", "Not started"], "Processing"],
    ["completed", ["Done", "Done", "Done"], "Completed"],
    ["failed", ["Done", "Failed", "Not reached"], "Processing"],
  ])("%s", (view, expectedSubs, expectedCurrent) => {
    expect(subs(view)).toEqual(expectedSubs);
    expect(current(view)).toEqual([expectedCurrent]);
  });

  it("marks the failed stage with the failed tone and icon", () => {
    expect(trackSteps("failed")[1]).toMatchObject({ tone: "failed", icon: "x" });
  });

  it("has copy for every view", () => {
    for (const view of ["queued", "processing", "completed", "failed"] as const) {
      expect(TRACK_COPY[view].headline).not.toBe("");
    }
  });
});

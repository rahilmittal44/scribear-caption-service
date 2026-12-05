import type { IconName } from "../components/Icon";
import type { JobStatus } from "./api";

export interface Step {
  label: string;
  sub: string;
  tone: "done" | "current" | "todo" | "failed";
  icon: IconName;
  current: boolean;
}

export const TRACK_COPY: Record<JobStatus, { headline: string; description: string }> = {
  queued: {
    headline: "Waiting in line",
    description:
      "Your video is in the queue. Captioning will start automatically when it reaches the front.",
  },
  processing: {
    headline: "Creating your captions",
    description:
      "Captioning a lecture-length video usually takes a few minutes. This page updates on its own when the file is ready.",
  },
  completed: {
    headline: "Your captions are ready",
    description: "Download the caption file and add it to your video.",
  },
  failed: {
    headline: "We couldn’t caption this video",
    description: "Captioning stopped before the file was finished.",
  },
};

/** Shown while the server cannot be reached, in place of the status description. */
export function connectionDescription(status: JobStatus): string {
  return `Last known status: ${status}. Your captions will be ready to download here once we can reconnect.`;
}

const LABELS = ["Queued", "Processing", "Completed"] as const;
type StepState = Omit<Step, "label">;

const DONE: StepState = { tone: "done", icon: "check", sub: "Done", current: false };
const TODO: StepState = { tone: "todo", icon: "clock", sub: "Not started", current: false };

function stepStates(status: JobStatus): [StepState, StepState, StepState] {
  switch (status) {
    case "queued":
      return [{ tone: "current", icon: "clock", sub: "Waiting", current: true }, TODO, TODO];
    case "processing":
      return [DONE, { tone: "current", icon: "process", sub: "In progress", current: true }, TODO];
    case "failed":
      return [
        DONE,
        { tone: "failed", icon: "x", sub: "Failed", current: true },
        { ...TODO, sub: "Not reached" },
      ];
    case "completed":
      return [DONE, DONE, { ...DONE, current: true }];
  }
}

export function trackSteps(status: JobStatus): Step[] {
  return stepStates(status).map((state, index) => ({ ...state, label: LABELS[index] ?? "" }));
}

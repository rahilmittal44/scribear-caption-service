import type { JobStatus } from "../lib/api";
import { Icon, type IconName } from "./Icon";

const BADGES: Record<JobStatus, { icon: IconName; label: string }> = {
  queued: { icon: "clock", label: "Queued" },
  processing: { icon: "process", label: "Processing" },
  completed: { icon: "check", label: "Completed" },
  failed: { icon: "x", label: "Failed" },
};

/** Status is always shown as an icon plus a word, never by color alone. */
export function Badge({ status }: { status: JobStatus }) {
  const badge = BADGES[status];
  return (
    <span className={`badge tone-${status}`}>
      <Icon name={badge.icon} size={18} />
      {badge.label}
    </span>
  );
}

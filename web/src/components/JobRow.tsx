import type { JobSummary } from "../lib/api";
import { displayUrl, formatSubmitted } from "../lib/format";
import { Link } from "../lib/router";
import { getToken, trackingPath } from "../lib/tokens";
import { Badge } from "./Badge";
import { Icon } from "./Icon";

export type DownloadState = "expired" | "error" | undefined;

interface JobRowProps {
  job: JobSummary;
  now: Date;
  download: DownloadState;
  onDownload: (jobId: string) => void;
}

export function JobRow({ job, now, download, onDownload }: JobRowProps) {
  const reason = job.status === "failed" ? job.error?.message : undefined;
  return (
    <div className="job-row">
      <div className="job-row-main">
        {/* The API has no video titles, so the link text is the video URL. */}
        <Link className="job-row-url" to={trackingPath(job.job_id, getToken(job.job_id))}>
          {displayUrl(job.media_url)}
        </Link>
        <div className="job-row-meta">
          <span>Submitted {formatSubmitted(job.created_at, now)}</span>
          {reason && <span className="text-failed">{reason}</span>}
          {download === "error" && (
            <span className="text-failed" role="alert">
              Download failed. Try again.
            </span>
          )}
        </div>
      </div>
      <div className="job-row-side">
        <div className="job-row-badge">
          <Badge status={job.status} />
        </div>
        <div className="job-row-action">
          {job.status === "completed" && download !== "expired" && (
            <button
              type="button"
              className="button button-primary button-small"
              onClick={() => onDownload(job.job_id)}
            >
              <Icon name="download" />
              Download .vtt
              <span className="visually-hidden"> for {displayUrl(job.media_url)}</span>
            </button>
          )}
          {job.status === "completed" && download === "expired" && (
            <button type="button" className="button button-expired button-small" disabled>
              <Icon name="hourglass" />
              Captions expired
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

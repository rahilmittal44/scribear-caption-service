import { Link } from "react-router";

import type { JobSummary } from "../lib/api";
import { displayUrl, formatDateTime } from "../lib/format";
import { Badge } from "./Badge";
import { Icon } from "./Icon";

export function JobRow({ job }: { job: JobSummary }) {
  const reason = job.status === "failed" ? job.error?.message : undefined;
  return (
    <div className="job-row">
      <div className="job-row-main">
        {/* The API has no video titles, so the link text is the video URL. */}
        <Link className="job-row-url" to={job.tracking_url}>
          {displayUrl(job.media_url)}
        </Link>
        <div className="job-row-meta">
          <span>Submitted {formatDateTime(job.created_at)}</span>
          {reason && <span className="text-failed">{reason}</span>}
        </div>
      </div>
      <div className="job-row-side">
        <div className="job-row-badge">
          <Badge status={job.status} />
        </div>
        <div className="job-row-action">
          {job.result_url && (
            <a className="button button-primary button-small" href={job.result_url}>
              <Icon name="download" />
              Download .vtt
              <span className="visually-hidden"> for {displayUrl(job.media_url)}</span>
            </a>
          )}
        </div>
      </div>
    </div>
  );
}

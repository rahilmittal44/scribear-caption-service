import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, useLocation } from "react-router";

import { Badge } from "../components/Badge";
import { Banner } from "../components/Banner";
import { Icon } from "../components/Icon";
import { Stepper } from "../components/Stepper";
import { TrackingLinkCard } from "../components/TrackingLinkCard";
import { Unavailable } from "../components/Unavailable";
import {
  ApiError,
  getJob,
  isUnfinished,
  listJobs,
  type JobDetail,
  type JobSummary,
} from "../lib/api";
import { displayUrl, formatClock } from "../lib/format";
import { HTTP_STATUS } from "../lib/httpStatus";
import { connectionDescription, TRACK_COPY, trackSteps } from "../lib/jobView";
import { JOBS_QUERY_KEY, pollWhile, RETRY_INTERVAL_SECONDS } from "../lib/queries";
import { tokenFromHash } from "../lib/tokens";

function BackLink() {
  return (
    <Link to="/" className="back-link">
      <Icon name="arrowleft" />
      Caption another video
    </Link>
  );
}

function CannotOpen() {
  return (
    <Unavailable icon="linkoff" title="We can’t open this job">
      This tracking link isn’t valid, or you don’t have access to it. Check that you copied the
      whole link, including the part after /jobs/.
    </Unavailable>
  );
}

function checkedLine(failing: boolean, unfinished: boolean, checkedAt: number): string {
  const time = formatClock(new Date(checkedAt));
  if (failing) return `Last successful check ${time}`;
  return unfinished ? `Checks automatically · Last checked ${time}` : `Updated ${time}`;
}

export function Track({ jobId }: { jobId: string }) {
  useEffect(() => {
    document.title = "Job status · ScribeAR Captions";
  }, []);

  return (
    <main className="page page-track" tabIndex={-1}>
      <BackLink />
      <TrackJob jobId={jobId} />
    </main>
  );
}

/** The job, or null once the server says this link cannot open it. */
function useJob(jobId: string, token: string | null) {
  return useQuery({
    queryKey: ["job", jobId, token],
    queryFn: async (): Promise<JobDetail | null> => {
      try {
        return await getJob(jobId, token);
      } catch (error) {
        // A malformed ID, an unknown job and a refused link are final answers.
        // Anything else is a connection or server problem, never a failed job.
        const refused =
          error instanceof ApiError &&
          (error.status === HTTP_STATUS.NOT_FOUND || error.status === HTTP_STATUS.FORBIDDEN);
        if (refused) return null;
        throw error;
      }
    },
    refetchInterval: pollWhile((job) => job !== null && isUnfinished(job.status)),
  });
}

/** The status endpoint omits the video URL. The session's own job list has it. */
function useSessionSummary(jobId: string): JobSummary | null {
  // Without the list the page still works, just without the video link.
  const jobsQuery = useQuery({ queryKey: JOBS_QUERY_KEY, queryFn: listJobs });
  return jobsQuery.data?.find((job) => job.job_id === jobId) ?? null;
}

function ConnectionBanner({
  unfinished,
  onCheckNow,
}: {
  unfinished: boolean;
  onCheckNow: () => void;
}) {
  return (
    <Banner
      tone="warning"
      icon="wifioff"
      role="alert"
      title="Can’t check for updates right now"
      action={
        <button type="button" className="button button-outline button-small" onClick={onCheckNow}>
          <Icon name="process" />
          Check now
        </button>
      }
    >
      This is a connection problem on our side or yours.{" "}
      {unfinished && (
        <>
          <strong>Your job has not failed</strong> and is still being processed.{" "}
        </>
      )}
      We’ll try again automatically in {RETRY_INTERVAL_SECONDS} seconds.
    </Banner>
  );
}

function JobHeading({ jobId, summary }: { jobId: string; summary: JobSummary | null }) {
  return (
    <div className="job-card-header">
      <span className="eyebrow">Video</span>
      <h1 className={summary ? "job-title job-title-url" : "job-title"}>
        {summary ? displayUrl(summary.media_url) : "YouTube video"}
      </h1>
      <div className="job-meta">
        {summary && (
          <a className="job-meta-link" href={summary.media_url} target="_blank" rel="noreferrer">
            Watch on YouTube
            <Icon name="external" size={16} />
            <span className="visually-hidden">(opens YouTube in a new tab)</span>
          </a>
        )}
        <span className="job-meta-id">
          Job ID <code>{jobId}</code>
        </span>
      </div>
    </div>
  );
}

function SafeToClose() {
  return (
    <div className="info-panel">
      <span className="info-panel-icon">
        <Icon name="info" size={22} />
      </span>
      <p>
        <strong>It’s safe to close this page.</strong> Captioning keeps running in the background.
        Come back any time with your tracking link below.
      </p>
    </div>
  );
}

function DownloadLink({ href }: { href: string }) {
  return (
    <div className="download-row">
      <a className="button button-primary button-large" href={href}>
        <Icon name="download" size={22} />
        Download captions (.vtt)
      </a>
      <span className="download-help">
        WebVTT file. Upload it to YouTube, Canvas, Kaltura or your video player.
      </span>
    </div>
  );
}

function FailedPanel({ reason }: { reason: string | undefined }) {
  return (
    <div className="failed">
      <Banner tone="error" icon="alert" title={reason || "Caption processing failed."}>
        Submit the video again, or try a different video.
      </Banner>
      <Link to="/" className="button button-primary button-large">
        Try another video
      </Link>
    </div>
  );
}

interface JobCardProps {
  job: JobDetail;
  failing: boolean;
  checkedAt: number;
}

function JobCard({ job, failing, checkedAt }: JobCardProps) {
  const summary = useSessionSummary(job.job_id);
  const { status } = job;
  const unfinished = isUnfinished(status);
  const copy = TRACK_COPY[status];
  return (
    <>
      <article className="card job-card">
        <JobHeading jobId={job.job_id} summary={summary} />
        <div className="job-card-body">
          <div className="status">
            <div className="status-top">
              <Badge status={status} />
              <span className="status-checked">{checkedLine(failing, unfinished, checkedAt)}</span>
            </div>
            {/* The "last checked" line stays outside so it is not re-announced on every poll. */}
            <div className="status-live" role="status" aria-live="polite">
              <h2>{copy.headline}</h2>
              <p>{failing && unfinished ? connectionDescription(status) : copy.description}</p>
            </div>
          </div>
          <Stepper steps={trackSteps(status)} />
          {unfinished && <SafeToClose />}
          {job.result_url && <DownloadLink href={job.result_url} />}
          {status === "failed" && <FailedPanel reason={job.error?.message} />}
        </div>
      </article>
      <TrackingLinkCard url={window.location.origin + job.tracking_url} />
    </>
  );
}

function TrackJob({ jobId }: { jobId: string }) {
  const token = tokenFromHash(useLocation().hash);
  const query = useJob(jobId, token);
  const job = query.data;
  if (job === null) return <CannotOpen />;

  const failing = query.isError;
  return (
    <>
      {failing && (
        <ConnectionBanner
          unfinished={job ? isUnfinished(job.status) : false}
          onCheckNow={() => void query.refetch()}
        />
      )}
      {!job && !failing && (
        <p className="hint" role="status">
          Loading this job…
        </p>
      )}
      {job && <JobCard job={job} failing={failing} checkedAt={query.dataUpdatedAt} />}
    </>
  );
}

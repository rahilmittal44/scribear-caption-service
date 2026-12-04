import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";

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
  type JobStatus,
  type JobSummary,
} from "../lib/api";
import { displayUrl, formatClock } from "../lib/format";
import { connectionDescription, TRACK_COPY, trackSteps, type TrackView } from "../lib/jobView";
import { HTTP_STATUS } from "../lib/httpStatus";
import { JOBS_QUERY_KEY, pollWhile, RETRY_INTERVAL_SECONDS } from "../lib/queries";
import { getToken, saveToken, tokenFromHash, trackingPath } from "../lib/tokens";
import { useCaptionDownload } from "../lib/useCaptionDownload";

function BackLink() {
  return (
    <Link to="/" className="back-link">
      <Icon name="arrowleft" />
      Caption another video
    </Link>
  );
}

function GoneCard({ gone }: { gone: Gone }) {
  return gone === "expired" ? (
    <Unavailable icon="hourglass" title="This job is no longer available">
      Jobs and their caption files are removed after a while, so this tracking link has expired.
      Submit the video again to get new captions.
    </Unavailable>
  ) : (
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

export function Track({ jobId }: { jobId: string | null }) {
  useEffect(() => {
    document.title = "Job status · ScribeAR Captions";
  }, []);

  return (
    <main className="page page-track" tabIndex={-1}>
      <BackLink />
      {jobId ? <TrackJob jobId={jobId} /> : <GoneCard gone="invalid" />}
    </main>
  );
}

type Gone = "invalid" | "expired";
type Loaded = { job: JobDetail; token: string | null } | { gone: Gone };
type Captions = ReturnType<typeof useCaptionDownload>;

/**
 * What a rejected lookup means: try the next way to prove access, a final
 * answer about the job, or (thrown) a connection or server problem.
 */
function lookupOutcome(error: unknown, canTryNext: boolean): Loaded | "next" {
  // Anything but an API answer is a connection or server problem, never a failed job.
  if (!(error instanceof ApiError)) throw error;
  if (error.status === HTTP_STATUS.FORBIDDEN && canTryNext) return "next";
  if (error.status === HTTP_STATUS.GONE) return { gone: "expired" };
  if (error.status === HTTP_STATUS.NOT_FOUND || error.status === HTTP_STATUS.FORBIDDEN) {
    return { gone: "invalid" };
  }
  throw error;
}

function useJob(jobId: string) {
  // Ways to prove access, tried in order: the token in the link, the token saved
  // when this browser submitted the job, then the session cookie alone (null).
  // The API rejects a bad token even with a valid cookie, so each is tried.
  const [candidates] = useState<(string | null)[]>(() => {
    const tokens = [tokenFromHash(window.location.hash), getToken(jobId)].filter(Boolean);
    return [...new Set(tokens), null];
  });
  // Later checks start from the access that worked last time.
  const firstTry = useRef(0);

  const query = useQuery({
    queryKey: ["job", jobId, candidates],
    queryFn: async (): Promise<Loaded> => {
      for (let index = firstTry.current; ; index += 1) {
        const token = candidates[index] ?? null;
        try {
          const job = await getJob(jobId, token);
          firstTry.current = index;
          if (token) saveToken(jobId, token);
          return { job, token };
        } catch (error) {
          const outcome = lookupOutcome(error, index + 1 < candidates.length);
          if (outcome !== "next") return outcome;
        }
      }
    },
    refetchInterval: pollWhile((loaded) => "job" in loaded && isUnfinished(loaded.job.status)),
  });
  const loaded = query.data;
  const found = loaded && "job" in loaded ? loaded : null;
  return {
    query,
    detail: found?.job ?? null,
    token: found?.token ?? null,
    gone: loaded && "gone" in loaded ? loaded.gone : null,
  };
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

function SafeToClose({ hasToken }: { hasToken: boolean }) {
  return (
    <div className="info-panel">
      <span className="info-panel-icon">
        <Icon name="info" size={22} />
      </span>
      <p>
        <strong>It’s safe to close this page.</strong> Captioning keeps running in the background.
        Come back any time{" "}
        {hasToken ? "with your tracking link below" : "from your recent jobs on the home page"}.
      </p>
    </div>
  );
}

function DownloadPanel({ captions }: { captions: Captions }) {
  const busy = captions.state === "busy";
  return (
    <div className="download">
      <div className="download-row">
        <button
          type="button"
          className={`button button-primary button-large${busy ? " button-busy" : ""}`}
          aria-disabled={busy || undefined}
          onClick={captions.start}
        >
          <Icon name={busy ? "spinner" : "download"} size={22} />
          {busy ? "Downloading…" : "Download captions (.vtt)"}
        </button>
        <span className="download-help">
          WebVTT file. Upload it to YouTube, Canvas, Kaltura or your video player.
        </span>
      </div>
      {captions.state === "error" && (
        <p className="field-error field-error-strong" role="alert">
          <Icon name="alert" />
          The download didn’t finish. Check your connection and try again.
        </p>
      )}
    </div>
  );
}

function ExpiredPanel({ mediaUrl }: { mediaUrl: string | undefined }) {
  return (
    <div className="download-row">
      <button type="button" className="button button-expired button-large" disabled>
        <Icon name="hourglass" size={22} />
        Captions expired
      </button>
      <Link className="text-link" to={mediaUrl ? `/?url=${encodeURIComponent(mediaUrl)}` : "/"}>
        Submit this video again
      </Link>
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

interface StatusSummaryProps {
  status: JobStatus;
  view: TrackView;
  failing: boolean;
  /** When the job was last loaded, in ms since the epoch. A loaded job always has one. */
  checkedAt: number;
}

function StatusSummary({ status, view, failing, checkedAt }: StatusSummaryProps) {
  const unfinished = isUnfinished(status);
  const copy = TRACK_COPY[view];
  return (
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
  );
}

interface JobCardProps {
  jobId: string;
  detail: JobDetail;
  token: string | null;
  failing: boolean;
  checkedAt: number;
  captions: Captions;
}

function JobCard({ jobId, detail, token, failing, checkedAt, captions }: JobCardProps) {
  const summary = useSessionSummary(jobId);
  const { status } = detail;
  const view: TrackView =
    status === "completed" && captions.state === "expired" ? "capexpired" : status;
  return (
    <>
      <article className="card job-card">
        <JobHeading jobId={jobId} summary={summary} />
        <div className="job-card-body">
          <StatusSummary status={status} view={view} failing={failing} checkedAt={checkedAt} />
          <Stepper steps={trackSteps(view)} />
          {isUnfinished(status) && <SafeToClose hasToken={token !== null} />}
          {view === "completed" && <DownloadPanel captions={captions} />}
          {view === "capexpired" && <ExpiredPanel mediaUrl={summary?.media_url} />}
          {view === "failed" && <FailedPanel reason={detail.error?.message} />}
        </div>
      </article>
      {token && <TrackingLinkCard url={window.location.origin + trackingPath(jobId, token)} />}
    </>
  );
}

function TrackJob({ jobId }: { jobId: string }) {
  const { query, detail, token, gone } = useJob(jobId);
  const captions = useCaptionDownload(jobId, token);
  if (gone) return <GoneCard gone={gone} />;

  const failing = query.isError;
  return (
    <>
      {failing && (
        <ConnectionBanner
          unfinished={detail ? isUnfinished(detail.status) : false}
          onCheckNow={() => void query.refetch()}
        />
      )}
      {!detail && !failing && (
        <p className="hint" role="status">
          Loading this job…
        </p>
      )}
      {detail && (
        <JobCard
          jobId={jobId}
          detail={detail}
          token={token}
          failing={failing}
          checkedAt={query.dataUpdatedAt}
          captions={captions}
        />
      )}
    </>
  );
}

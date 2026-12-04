import { useCallback, useEffect, useState } from "react";

import { Badge } from "../components/Badge";
import { Banner } from "../components/Banner";
import { Icon } from "../components/Icon";
import { Stepper } from "../components/Stepper";
import { TrackingLinkCard } from "../components/TrackingLinkCard";
import { Unavailable } from "../components/Unavailable";
import {
  ApiError,
  downloadCaptions,
  getJob,
  isUnfinished,
  listJobs,
  type JobDetail,
  type JobSummary,
} from "../lib/api";
import { displayUrl, formatClock } from "../lib/format";
import { CONNECTION_DESCRIPTION, TRACK_COPY, trackSteps, type TrackView } from "../lib/jobView";
import { Link } from "../lib/router";
import { getToken, saveToken, tokenFromHash, trackingPath } from "../lib/tokens";
import { RETRY_INTERVAL_SECONDS, usePolling } from "../lib/usePolling";

const HTTP_FORBIDDEN = 403;
const HTTP_NOT_FOUND = 404;
const HTTP_CONFLICT = 409;
const HTTP_GONE = 410;

type Gone = "invalid" | "expired";
type Loaded = { job: JobDetail; access: number } | { gone: Gone };
type Download = "idle" | "busy" | "expired" | "error";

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

function checkedLine(failing: boolean, unfinished: boolean, at: Date | null): string {
  if (!at) return "";
  const time = formatClock(at);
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

function TrackJob({ jobId }: { jobId: string }) {
  // Ways to prove access, tried in order: the token in the link, the token saved
  // when this browser submitted the job, then the session cookie alone (null).
  // The API rejects a bad token even with a valid cookie, so each is tried.
  const [candidates] = useState<(string | null)[]>(() => {
    const tokens = [tokenFromHash(window.location.hash), getToken(jobId)].filter(Boolean);
    return [...new Set(tokens), null];
  });
  const [access, setAccess] = useState(0);
  const token = candidates[access] ?? null;
  const [detail, setDetail] = useState<JobDetail | null>(null);
  const [gone, setGone] = useState<Gone | null>(null);
  const [summary, setSummary] = useState<JobSummary | null>(null);
  const [download, setDownload] = useState<Download>("idle");

  const load = useCallback(async (): Promise<Loaded> => {
    let index = access;
    for (;;) {
      try {
        return { job: await getJob(jobId, candidates[index] ?? null), access: index };
      } catch (error) {
        // Anything but an API answer is a connection or server problem, never a failed job.
        if (!(error instanceof ApiError)) throw error;
        if (error.status === HTTP_FORBIDDEN && index + 1 < candidates.length) {
          index += 1;
        } else if (error.status === HTTP_GONE) {
          return { gone: "expired" };
        } else if (error.status === HTTP_NOT_FOUND || error.status === HTTP_FORBIDDEN) {
          return { gone: "invalid" };
        } else {
          throw error;
        }
      }
    }
  }, [jobId, candidates, access]);

  const show = useCallback(
    (loaded: Loaded) => {
      if ("gone" in loaded) {
        setGone(loaded.gone);
        return false;
      }
      setDetail(loaded.job);
      setAccess(loaded.access);
      const working = candidates[loaded.access];
      if (working) saveToken(jobId, working);
      return isUnfinished(loaded.job.status);
    },
    [jobId, candidates],
  );
  const polling = usePolling(load, show);

  // The status endpoint omits the video URL. The session's own list has it.
  useEffect(() => {
    let cancelled = false;
    listJobs()
      .then((jobs) => {
        if (!cancelled) setSummary(jobs.find((job) => job.job_id === jobId) ?? null);
      })
      .catch(() => {
        // Without the list the page still works, just without the video link.
      });
    return () => {
      cancelled = true;
    };
  }, [jobId]);

  const onDownload = async () => {
    setDownload("busy");
    try {
      await downloadCaptions(jobId, token);
      setDownload("idle");
    } catch (error) {
      setDownload(error instanceof ApiError && error.status === HTTP_CONFLICT ? "expired" : "error");
    }
  };

  if (gone) return <GoneCard gone={gone} />;

  const connectionBanner = polling.failing && (
    <Banner
      tone="warning"
      icon="wifioff"
      role="alert"
      title="Can’t check for updates right now"
      action={
        <button type="button" className="button button-outline button-small" onClick={polling.checkNow}>
          <Icon name="process" />
          Check now
        </button>
      }
    >
      This is a connection problem on our side or yours.{" "}
      {detail && isUnfinished(detail.status) && (
        <>
          <strong>Your job has not failed</strong> and is still being processed.{" "}
        </>
      )}
      We’ll try again automatically in {RETRY_INTERVAL_SECONDS} seconds.
    </Banner>
  );

  if (!detail) {
    return (
      connectionBanner || (
        <p className="hint" role="status">
          Loading this job…
        </p>
      )
    );
  }

  const unfinished = isUnfinished(detail.status);
  const view: TrackView =
    detail.status === "completed" && download === "expired" ? "capexpired" : detail.status;
  const copy = TRACK_COPY[view];
  const description =
    polling.failing && (detail.status === "queued" || detail.status === "processing")
      ? CONNECTION_DESCRIPTION[detail.status]
      : copy.description;

  return (
    <>
      {connectionBanner}

      <article className="card job-card">
        <div className="job-card-header">
          <span className="eyebrow">Video</span>
          <h1 className={summary ? "job-title job-title-url" : "job-title"}>
            {summary ? displayUrl(summary.media_url) : "YouTube video"}
          </h1>
          <div className="job-meta">
            {summary && (
              <a
                className="job-meta-link"
                href={summary.media_url}
                target="_blank"
                rel="noreferrer"
              >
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

        <div className="job-card-body">
          <div className="status">
            <div className="status-top">
              <Badge status={detail.status} />
              <span className="status-checked">
                {checkedLine(polling.failing, unfinished, polling.lastCheckedAt)}
              </span>
            </div>
            {/* The "last checked" line stays outside so it is not re-announced on every poll. */}
            <div className="status-live" role="status" aria-live="polite">
              <h2>{copy.headline}</h2>
              <p>{description}</p>
            </div>
          </div>

          <Stepper steps={trackSteps(view)} />

          {unfinished && (
            <div className="info-panel">
              <span className="info-panel-icon">
                <Icon name="info" size={22} />
              </span>
              <p>
                <strong>It’s safe to close this page.</strong> Captioning keeps running in the
                background. Come back any time{" "}
                {token ? "with your tracking link below" : "from your recent jobs on the home page"}
                .
              </p>
            </div>
          )}

          {view === "completed" && (
            <div className="download">
              <div className="download-row">
                <button
                  type="button"
                  className={
                    download === "busy"
                      ? "button button-primary button-large button-busy"
                      : "button button-primary button-large"
                  }
                  aria-disabled={download === "busy" || undefined}
                  onClick={() => {
                    if (download !== "busy") void onDownload();
                  }}
                >
                  <Icon name={download === "busy" ? "spinner" : "download"} size={22} />
                  {download === "busy" ? "Downloading…" : "Download captions (.vtt)"}
                </button>
                <span className="download-help">
                  WebVTT file. Upload it to YouTube, Canvas, Kaltura or your video player.
                </span>
              </div>
              {download === "error" && (
                <p className="field-error field-error-strong" role="alert">
                  <Icon name="alert" />
                  The download didn’t finish. Check your connection and try again.
                </p>
              )}
            </div>
          )}

          {view === "capexpired" && (
            <div className="download-row">
              <button type="button" className="button button-expired button-large" disabled>
                <Icon name="hourglass" size={22} />
                Captions expired
              </button>
              <Link
                className="text-link"
                to={summary ? `/?url=${encodeURIComponent(summary.media_url)}` : "/"}
              >
                Submit this video again
              </Link>
            </div>
          )}

          {view === "failed" && (
            <div className="failed">
              <Banner
                tone="error"
                icon="alert"
                title={detail.error?.message || "Caption processing failed."}
              >
                Submit the video again, or try a different video.
              </Banner>
              <Link to="/" className="button button-primary button-large">
                Try another video
              </Link>
            </div>
          )}
        </div>
      </article>

      {token && (
        <TrackingLinkCard url={window.location.origin + trackingPath(jobId, token)} />
      )}
    </>
  );
}

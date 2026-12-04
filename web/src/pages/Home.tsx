import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { Banner } from "../components/Banner";
import { Icon } from "../components/Icon";
import { JobRow, type DownloadState } from "../components/JobRow";
import {
  ApiError,
  downloadCaptions,
  isUnfinished,
  listJobs,
  newIdempotencyKey,
  submitJob,
  type JobSummary,
} from "../lib/api";
import { formatRetry } from "../lib/format";
import { Link, navigate } from "../lib/router";
import { saveToken, tokenFromHash } from "../lib/tokens";
import { usePolling } from "../lib/usePolling";
import { checkYoutubeUrl } from "../lib/youtubeUrl";

// Long enough to read or hear "Job created" before the tracking page opens.
export const REDIRECT_DELAY_MS = 1_200;
// How often "6 min ago" is recalculated while the page stays open.
const CLOCK_REFRESH_MS = 60_000;

const HTTP_BAD_REQUEST = 400;
const HTTP_CONFLICT = 409;
const HTTP_TOO_MANY_REQUESTS = 429;
// Nginx answers with these when Django is down or overloaded.
const HTTP_UNAVAILABLE = new Set([502, 503, 504]);

type Submit =
  | { kind: "idle" | "submitting" | "invalid" | "playlist" | "capacity" | "error" }
  | { kind: "success"; trackingUrl: string }
  | { kind: "ratelimit"; message: string; retryAfterSeconds: number | null };

function rejection(error: unknown): Submit {
  if (error instanceof ApiError) {
    if (error.status === HTTP_TOO_MANY_REQUESTS) {
      return {
        kind: "ratelimit",
        message: error.message,
        retryAfterSeconds: error.retryAfterSeconds,
      };
    }
    if (HTTP_UNAVAILABLE.has(error.status)) return { kind: "capacity" };
    if (error.status === HTTP_BAD_REQUEST && error.code === "INVALID_MEDIA_URL") {
      return { kind: "invalid" };
    }
  }
  return { kind: "error" };
}

function RateLimitBanner({ submit }: { submit: Extract<Submit, { kind: "ratelimit" }> }) {
  const retry =
    submit.retryAfterSeconds === null ? null : formatRetry(submit.retryAfterSeconds, new Date());
  return (
    <Banner tone="warning" icon="clock" role="alert" title="Too many videos in progress">
      {submit.message || "Wait for one of your videos to finish before submitting another."} Your
      link was not submitted.
      {retry && (
        <>
          {" "}
          Try again after <strong>{retry.time}</strong>, in about {retry.minutes}{" "}
          {retry.minutes === 1 ? "minute" : "minutes"}.
        </>
      )}
    </Banner>
  );
}

export function Home() {
  const [url, setUrl] = useState(
    () => new URLSearchParams(window.location.search).get("url") ?? "",
  );
  const [submit, setSubmit] = useState<Submit>({ kind: "idle" });
  const [jobs, setJobs] = useState<JobSummary[] | null>(null);
  const [now, setNow] = useState(() => new Date());
  const [downloads, setDownloads] = useState<Record<string, DownloadState>>({});

  const input = useRef<HTMLInputElement>(null);
  const redirect = useRef<number | undefined>(undefined);
  // Reused when the same link is retried, so a lost response cannot create a second job.
  const pendingKey = useRef<{ url: string; key: string } | null>(null);

  const mounted = useRef(true);
  const downloading = useRef(new Set<string>());

  useEffect(() => {
    document.title = "ScribeAR Captions";
    mounted.current = true;
    const clock = window.setInterval(() => setNow(new Date()), CLOCK_REFRESH_MS);
    return () => {
      mounted.current = false;
      window.clearInterval(clock);
      window.clearTimeout(redirect.current);
    };
  }, []);

  const showJobs = useCallback((list: JobSummary[]) => {
    setJobs(list);
    setNow(new Date());
    return list.some((job) => isUnfinished(job.status));
  }, []);
  const polling = usePolling(listJobs, showJobs);

  const busy = submit.kind === "submitting";
  const fieldError = submit.kind === "invalid" || submit.kind === "playlist";

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (busy || submit.kind === "success") return;

    const checked = checkYoutubeUrl(url);
    if (!checked.ok) {
      setSubmit({ kind: checked.reason });
      input.current?.focus();
      return;
    }
    if (pendingKey.current?.url !== checked.url) {
      pendingKey.current = { url: checked.url, key: newIdempotencyKey() };
    }

    setSubmit({ kind: "submitting" });
    try {
      const accepted = await submitJob(checked.url, pendingKey.current.key);
      pendingKey.current = null;
      const token = tokenFromHash(new URL(accepted.tracking_url, window.location.origin).hash);
      if (token) saveToken(accepted.job_id, token);
      // The user may have opened another page while the request was in flight.
      if (!mounted.current) return;
      setSubmit({ kind: "success", trackingUrl: accepted.tracking_url });
      redirect.current = window.setTimeout(
        () => navigate(accepted.tracking_url),
        REDIRECT_DELAY_MS,
      );
    } catch (error) {
      if (!mounted.current) return;
      // The job may exist even though its response was lost, so reload the list.
      polling.checkNow();
      const rejected = rejection(error);
      setSubmit(rejected);
      if (rejected.kind === "invalid") input.current?.focus();
    }
  };

  const onDownload = async (jobId: string) => {
    // A double click must not fetch and save the same file twice.
    if (downloading.current.has(jobId)) return;
    downloading.current.add(jobId);
    let outcome: DownloadState;
    try {
      // The list belongs to this browser session, so its cookie authorizes the download.
      await downloadCaptions(jobId, null);
    } catch (error) {
      // 409 means the job completed but its caption file is no longer stored.
      outcome = error instanceof ApiError && error.status === HTTP_CONFLICT ? "expired" : "error";
    }
    downloading.current.delete(jobId);
    setDownloads((current) => ({ ...current, [jobId]: outcome }));
  };

  return (
    <main className="page page-home" tabIndex={-1}>
      <section className="submit" aria-labelledby="h-submit">
        <div className="intro">
          <h1 id="h-submit">Caption a YouTube video</h1>
          <p>
            Paste a link to a YouTube video and get a WebVTT caption file (.vtt) to download. Only
            public videos work.
          </p>
        </div>

        {submit.kind === "ratelimit" && <RateLimitBanner submit={submit} />}
        {submit.kind === "capacity" && (
          <Banner tone="warning" icon="alert" role="alert" title="The service is busy right now">
            Many videos are being captioned at the moment, so your link was not submitted. Please
            try again in a few minutes.
          </Banner>
        )}
        {submit.kind === "error" && (
          <Banner tone="warning" icon="alert" role="alert" title="We couldn’t submit your video">
            Something went wrong while sending your link. Check your connection and try again.
          </Banner>
        )}
        {submit.kind === "success" && (
          <Banner tone="success" icon="check" role="status" title="Job created">
            Opening the tracking page… <Link to={submit.trackingUrl}>Open it now</Link>
          </Banner>
        )}

        <form className="card submit-form" aria-labelledby="h-submit" noValidate onSubmit={onSubmit}>
          <label htmlFor="yt-url">YouTube video URL</label>
          <div className="submit-row">
            <input
              id="yt-url"
              ref={input}
              className={fieldError ? "url-input url-input-error" : "url-input"}
              type="url"
              inputMode="url"
              autoComplete="off"
              spellCheck={false}
              placeholder="https://www.youtube.com/watch?v=…"
              value={url}
              readOnly={busy}
              aria-invalid={fieldError || undefined}
              aria-describedby={fieldError ? "yt-err" : "yt-hint"}
              onChange={(event) => {
                setUrl(event.target.value);
                // The message described the old text, so it goes once that changes.
                if (fieldError) setSubmit({ kind: "idle" });
              }}
            />
            <button
              type="submit"
              className={busy ? "button button-primary button-busy" : "button button-primary"}
              aria-disabled={busy || undefined}
              aria-busy={busy || undefined}
            >
              {busy && <Icon name="spinner" />}
              {busy ? "Submitting…" : "Generate captions"}
            </button>
          </div>

          {busy && (
            <p id="yt-hint" className="hint" role="status">
              Submitting your video. This usually takes a few seconds.
            </p>
          )}
          {!busy && !fieldError && (
            <p id="yt-hint" className="hint">
              One video per submission. Playlists and private videos aren’t supported.
            </p>
          )}
          {submit.kind === "invalid" && (
            <p id="yt-err" className="field-error field-error-strong" role="alert">
              <Icon name="alert" />
              Enter a supported public YouTube video URL.
            </p>
          )}
          {submit.kind === "playlist" && (
            <div id="yt-err" className="field-error" role="alert">
              <Icon name="alert" />
              <span>
                <strong>This is a playlist link.</strong>{" "}
                <span className="text-ink">
                  Playlists aren’t supported. Open one video from the playlist on YouTube and paste
                  its link instead.
                </span>
              </span>
            </div>
          )}
        </form>
      </section>

      <section className="recent" aria-labelledby="h-jobs">
        <h2 id="h-jobs">Your recent jobs</h2>
        <p className="recent-note">
          <span className="recent-note-icon">
            <Icon name="info" />
          </span>
          <span>
            This list is saved in this browser only. To get back to a job from another device, save
            its tracking link. Statuses update automatically.
          </span>
        </p>

        {polling.failing && (
          <p className="hint" role="status">
            {jobs === null
              ? "Can’t load your recent jobs right now. We’ll try again automatically."
              : "Can’t refresh these statuses right now. We’ll try again automatically."}
          </p>
        )}
        {jobs !== null && jobs.length > 0 && (
          <ul className="job-list" role="list" aria-label="Recent jobs">
            {jobs.map((job) => (
              <li key={job.job_id}>
                <JobRow
                  job={job}
                  now={now}
                  download={downloads[job.job_id]}
                  onDownload={(jobId) => void onDownload(jobId)}
                />
              </li>
            ))}
          </ul>
        )}
        {jobs !== null && jobs.length === 0 && (
          <div className="empty">
            <span className="empty-icon">
              <Icon name="inbox" size={40} />
            </span>
            <p className="empty-title">No jobs yet</p>
            <p className="empty-body">
              Videos you submit from this browser will appear here with their status and download
              link.
            </p>
          </div>
        )}
      </section>
    </main>
  );
}

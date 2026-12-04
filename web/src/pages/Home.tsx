import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type RefObject, type SubmitEvent } from "react";
import { Link, useNavigate } from "react-router";

import { Banner } from "../components/Banner";
import { Icon } from "../components/Icon";
import { JobRow } from "../components/JobRow";
import { ApiError, isUnfinished, listJobs, newIdempotencyKey, submitJob } from "../lib/api";
import { HTTP_STATUS } from "../lib/httpStatus";
import { JOBS_QUERY_KEY, pollWhile } from "../lib/queries";
import { saveToken, tokenFromHash } from "../lib/tokens";

// Long enough to read or hear "Job created" before the tracking page opens.
export const REDIRECT_DELAY_MS = 1_200;
// How often "6 min ago" is recalculated while the page stays open.
const CLOCK_REFRESH_MS = 60_000;
const INVALID_URL_MESSAGE = "Enter a supported public YouTube video URL.";
// Nginx answers with these when Django is down or overloaded.
const UNAVAILABLE_STATUSES = new Set<number>([
  HTTP_STATUS.BAD_GATEWAY,
  HTTP_STATUS.SERVICE_UNAVAILABLE,
  HTTP_STATUS.GATEWAY_TIMEOUT,
]);

type Rejection =
  | { kind: "capacity" | "error" }
  | { kind: "invalid"; message: string }
  | { kind: "ratelimit"; message: string };

function rejection(error: Error): Rejection {
  if (error instanceof ApiError) {
    if (error.status === HTTP_STATUS.TOO_MANY_REQUESTS) {
      return { kind: "ratelimit", message: error.message };
    }
    if (UNAVAILABLE_STATUSES.has(error.status)) return { kind: "capacity" };
    // The server is the one place that decides which links are supported.
    if (error.status === HTTP_STATUS.BAD_REQUEST && error.code === "INVALID_MEDIA_URL") {
      return { kind: "invalid", message: error.message || INVALID_URL_MESSAGE };
    }
  }
  return { kind: "error" };
}

function SubmitFeedback({
  rejected,
  trackingUrl,
}: {
  rejected: Rejection | null;
  trackingUrl: string | undefined;
}) {
  if (trackingUrl) {
    return (
      <Banner tone="success" icon="check" role="status" title="Job created">
        Opening the tracking page… <Link to={trackingUrl}>Open it now</Link>
      </Banner>
    );
  }
  switch (rejected?.kind) {
    case "ratelimit":
      return (
        <Banner tone="warning" icon="clock" role="alert" title="Too many videos in progress">
          {rejected.message || "Wait for one of your videos to finish before submitting another."}{" "}
          Your link was not submitted.
        </Banner>
      );
    case "capacity":
      return (
        <Banner tone="warning" icon="alert" role="alert" title="The service is busy right now">
          Many videos are being captioned at the moment, so your link was not submitted. Please try
          again in a few minutes.
        </Banner>
      );
    case "error":
      return (
        <Banner tone="warning" icon="alert" role="alert" title="We couldn’t submit your video">
          Something went wrong while sending your link. Check your connection and try again.
        </Banner>
      );
    default:
      return null;
  }
}

/** The line under the field: an error, the busy notice, or the usual hint. */
function FieldMessage({ busy, fieldError }: { busy: boolean; fieldError: string | null }) {
  if (fieldError) {
    return (
      <p id="yt-err" className="field-error field-error-strong" role="alert">
        <Icon name="alert" />
        {fieldError}
      </p>
    );
  }
  return busy ? (
    <p id="yt-hint" className="hint" role="status">
      Submitting your video. This usually takes a few seconds.
    </p>
  ) : (
    <p id="yt-hint" className="hint">
      One video per submission. Playlists and private videos aren’t supported.
    </p>
  );
}

interface UrlFormProps {
  url: string;
  busy: boolean;
  fieldError: string | null;
  input: RefObject<HTMLInputElement | null>;
  onChange: (url: string) => void;
  onSubmit: (event: SubmitEvent<HTMLFormElement>) => void;
}

function UrlForm({ url, busy, fieldError, input, onChange, onSubmit }: UrlFormProps) {
  return (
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
          aria-invalid={fieldError ? true : undefined}
          aria-describedby={fieldError ? "yt-err" : "yt-hint"}
          onChange={(event) => {
            onChange(event.target.value);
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

      <FieldMessage busy={busy} fieldError={fieldError} />
    </form>
  );
}

function RecentJobs() {
  const [now, setNow] = useState(() => new Date());
  const jobsQuery = useQuery({
    queryKey: JOBS_QUERY_KEY,
    queryFn: listJobs,
    refetchInterval: pollWhile((jobs) => jobs.some((job) => isUnfinished(job.status))),
  });
  const jobs = jobsQuery.data;

  useEffect(() => {
    const clock = window.setInterval(() => {
      setNow(new Date());
    }, CLOCK_REFRESH_MS);
    return () => {
      window.clearInterval(clock);
    };
  }, []);

  return (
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

      {jobsQuery.isError && (
        <p className="hint" role="status">
          {jobs === undefined
            ? "Can’t load your recent jobs right now. We’ll try again automatically."
            : "Can’t refresh these statuses right now. We’ll try again automatically."}
        </p>
      )}
      {jobs && jobs.length > 0 && (
        <ul className="job-list" role="list" aria-label="Recent jobs">
          {jobs.map((job) => (
            <li key={job.job_id}>
              <JobRow job={job} now={now} />
            </li>
          ))}
        </ul>
      )}
      {jobs?.length === 0 && (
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
  );
}

export function Home() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [url, setUrl] = useState(
    () => new URLSearchParams(window.location.search).get("url") ?? "",
  );
  const input = useRef<HTMLInputElement>(null);
  // Reused when the same link is retried, so a lost response cannot create a second job.
  const pendingKey = useRef<{ url: string; key: string } | null>(null);

  const submission = useMutation({
    mutationFn: ({ link, key }: { link: string; key: string }) => submitJob(link, key),
    onSuccess: (accepted) => {
      pendingKey.current = null;
      const token = tokenFromHash(new URL(accepted.tracking_url, window.location.origin).hash);
      if (token) saveToken(accepted.job_id, token);
    },
    // The job may exist even though its response was lost, so reload the list.
    onError: () => {
      void queryClient.invalidateQueries({ queryKey: JOBS_QUERY_KEY });
    },
  });
  const trackingUrl = submission.data?.tracking_url;
  const rejected = submission.error ? rejection(submission.error) : null;
  const fieldError = rejected?.kind === "invalid" ? rejected.message : null;

  useEffect(() => {
    document.title = "ScribeAR Captions";
  }, []);

  // Leaving the page before the delay cancels the redirect.
  useEffect(() => {
    if (!trackingUrl) return undefined;
    const redirect = window.setTimeout(() => {
      void navigate(trackingUrl);
    }, REDIRECT_DELAY_MS);
    return () => {
      window.clearTimeout(redirect);
    };
  }, [trackingUrl, navigate]);

  const onSubmit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submission.isPending || trackingUrl) return;
    const link = url.trim();
    if (pendingKey.current?.url !== link) {
      pendingKey.current = { url: link, key: newIdempotencyKey() };
    }
    submission.mutate(
      { link, key: pendingKey.current.key },
      // Callbacks passed to mutate are skipped once the user has left the page.
      {
        onError: (error) => {
          if (rejection(error).kind === "invalid") input.current?.focus();
        },
      },
    );
  };

  const onChange = (value: string) => {
    setUrl(value);
    // The message described the old text, so it goes once that changes.
    if (fieldError) submission.reset();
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
        <SubmitFeedback rejected={rejected} trackingUrl={trackingUrl} />
        <UrlForm
          url={url}
          busy={submission.isPending}
          fieldError={fieldError}
          input={input}
          onChange={onChange}
          onSubmit={onSubmit}
        />
      </section>
      <RecentJobs />
    </main>
  );
}

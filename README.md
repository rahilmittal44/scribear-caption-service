# ScribeAR Caption Service

ScribeAR will turn a public YouTube video URL into downloadable WebVTT captions.

## Local development

From a fresh checkout, install Docker with Compose v2 and run the following
from the repository root:

```sh
cp -n .env.example .env
docker compose up --build --detach --wait
curl --fail http://127.0.0.1:8080/api/health/
```

Compose refuses to start until `DJANGO_SECRET_KEY` and `POSTGRES_PASSWORD`
are set. The example values work for local development and CI. The website and
automated tests can run without a Lumen key. To run live captioning, set
`LUMEN_API_KEY` in `.env` before starting the stack.

Open http://127.0.0.1:8080 for the website. Nginx serves the built frontend and
proxies same-origin API calls to Django. The health endpoint checks PostgreSQL.
Set `SCRIBEAR_PORT` in your shell or an untracked `.env` file to change the port.

Stop the stack with `docker compose down`. The named volume keeps PostgreSQL data.
The example values in `.env.example` are public and only for local
development and CI. Before deploying to the VM, set unique secrets in that
machine's `.env`, for example with
`python3 -c "import secrets; print(secrets.token_urlsafe(50))"`, and configure
allowed hosts and HTTPS. Changing `DJANGO_SECRET_KEY` signs users out and
invalidates existing tracking links. Changing `POSTGRES_PASSWORD` after the
database volume exists requires updating the password inside PostgreSQL too.

Django reads its environment through `Environment` in
`backend/scribear/environment.py`. A missing or malformed variable stops
startup with every bad variable named; secrets stay masked. An empty variable
keeps the default:

| Variable | Default |
| --- | --- |
| `DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD` | none, required |
| `DJANGO_ALLOWED_HOSTS` | none, required; comma-separated |
| `POSTGRES_HOST`, `POSTGRES_DB`, `POSTGRES_USER` | none, required; Compose sets them |
| `SCRIBEAR_DATA_DIR` | `/data` |
| `SCRIBEAR_REDIS_URL` | `redis://redis:6379/0` |
| `SCRIBEAR_SESSION_COOKIE_NAME` | `scribear_session` |
| `SCRIBEAR_SESSION_COOKIE_MAX_AGE` | `1209600` (14 days), positive seconds |
| `SCRIBEAR_SESSION_COOKIE_SECURE` | `false`; also accepts `1/0`, `yes/no`, `on/off` |
| `SCRIBEAR_MAX_UNFINISHED_JOBS_PER_SESSION` | `5`, positive |
| `SCRIBEAR_RECENT_JOBS_LIMIT` | `50`, positive |
| `SCRIBEAR_LOG_LEVEL` | `INFO`; one of `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |

## Submitting jobs

Send a JSON `POST /api/session/` with an empty object before submitting the
first job. Wait for the `204` response. The browser retains Django's signed
session cookie and receives a `csrftoken` cookie. Send that CSRF value in the
`X-CSRFToken` header on `POST /api/jobs/`. A missing or invalid CSRF token
returns `403 CSRF_FAILED`. A request that passes CSRF validation but has no
valid session returns `SESSION_REQUIRED`.

Send each new job with a fresh `Idempotency-Key`. If the response is lost,
retry with the same session cookie, key and video to get the existing job ID
and shareable tracking URL. To look up a shared job, pass the signed token
from the URL fragment as an `Authorization: Bearer <token>` header, or as
`?token=<token>` where a header is impossible, such as a download link. The
session that submitted a job can always see it, even if it sends a wrong token.
Every job response includes `tracking_url`, the shareable link with its token,
and `result_url`, a download link with the token in its query string, once
captions are ready. The token in `result_url` appears in server access logs; it
grants the same access as the tracking link itself.
Reusing a key for a different video returns `409 Conflict`. A deliberate
resubmission uses a fresh key even when the video is the same.

Each browser session can have up to five unfinished jobs by default.
At the cap, a new submission returns `429 TOO_MANY_UNFINISHED_JOBS`.
Finishing a job frees a slot, and a retry can still retrieve an existing job.

## Website

The website in `web/` is a React app built with Vite. It uses TanStack Query
for API data and polling, React Router for pages, and lucide-react for icons.
The `web` image builds
it and Nginx serves the result, so `docker compose up --build` is enough to
see a change. It has two pages:

- `/` submits a YouTube link and lists the browser session's recent jobs from
  `GET /api/jobs/`. Each row links to the job's tracking page, so a lost
  tracking link can be found again in the same browser. The session cookie
  lasts 14 days from the last visit (`SCRIBEAR_SESSION_COOKIE_MAX_AGE`), and
  every response renews it.
- `/jobs/<job_id>#token=<token>` is the tracking page. It polls
  `GET /api/jobs/<job_id>/` every 5 seconds until the job completes or fails,
  and downloads the VTT from `GET /api/jobs/<job_id>/result/`.

For faster edits, run the Vite dev server against a running Compose stack.
It needs Node 24 and forwards `/api` to `127.0.0.1:8080`:

```sh
cd web
npm ci
npm run dev
```

The design came from mockups that assumed a few API behaviors the backend
does not have yet. The website works without them, and each is a small
backend follow-up:

| Mockup | Today | Website behavior |
| --- | --- | --- |
| Video titles | The API has no title | Shows the video URL |
| Video URL on the tracking page | `GET /api/jobs/<job_id>/` omits `media_url` | Shown only in the browser that submitted the job, from the session's list |
| Hourly rate limit with `Retry-After` | `429` only for too many unfinished jobs | Shows the server's message |
| "Captions expired" state and expired job page | Nothing removes caption files or jobs yet | Not built. Add it together with media cleanup |
| Failure reasons such as "video is private" | One generic captioning error | Shows the API's `error.message` |
| Recent jobs kept in `localStorage` | `GET /api/jobs/` lists the session's jobs | Uses the server list, which includes each job's tracking link |
| "Save your tracking link" on every job | Every job response has `tracking_url` | Shown on every tracking page |

Three more choices differ from the mockups on purpose:

- The "last checked" time sits outside the live status region, so a screen
  reader announces a status change once and not every 5 seconds.
- The `429` banner is titled "Too many videos in progress", because the limit
  is on unfinished jobs and not on submissions per hour.
- A submission that fails for any other reason shows "We couldn’t submit your
  video". The mockups had no state for it.

The server alone decides which links it accepts. The website sends the link
as typed and shows the reason from a `400 INVALID_MEDIA_URL`, such as the
playlist message from `api/validators.py`.

A tracking page sends the token from its link. The links it shows for sharing
and downloading come from the server, so a mistyped link still opens for the
browser that submitted the job and still offers the correct link to save.

Before an HTTPS deployment, the proxy needs to send `X-Forwarded-Proto` and
Django needs `SECURE_PROXY_SSL_HEADER` and `CSRF_TRUSTED_ORIGINS`. Without
them Django answers every submission with `403 CSRF_FAILED`.

Submitting a job does not start any work yet, so a new job stays `Queued`
until media acquisition is added.

## Backend captioning

For a job in `QUEUED_CAPTIONING` with a local file already recorded in
`media_location`, run the one-job caption command:

```sh
docker compose exec -T backend python manage.py caption_job <job_id>
```

The command writes `/data/jobs/<job_id>/<job_id>.vtt` and marks the job completed
so the existing result endpoint can serve the file. Rerun the command to retry
a job that failed during captioning. Media acquisition supplies the input file.

Once acquired media is available, the job worker can call the synchronous
captioning stage with local filesystem paths:

```python
from captioning import caption_file

# Use the ID assigned at submission so the download matches the tracked job.
captions_path = caption_file(media_path, job_dir / f"{job_id}.vtt")
```

Both arguments are `pathlib.Path` objects. The backend image includes FFmpeg
and the captioning package. Compose passes the `LUMEN_*` variables from the
local environment or ignored `.env` file to the backend at runtime. The named
`job-media` volume stores media under `/data/jobs/<job_id>/`. Successful
chunks are cached beside the output for retries. The function returns the
finished VTT path after the file is written and raises on failure.

Lumen settings live in `backend/captioning/config.py`. Each one can be
overridden by an environment variable; an empty variable keeps the default:

| Variable | Default |
| --- | --- |
| `LUMEN_API_KEY` | none, required |
| `LUMEN_BASE_URL` | `https://lumen.ncsa.illinois.edu/v1` |
| `LUMEN_MODEL` | `granite-speech-4.1-2b-plus` |
| `LUMEN_TIMEOUT_SECONDS` | `240` |
| `LUMEN_MAX_RETRIES` | `2`, for rate limits, server errors and dropped connections |
| `LUMEN_MAX_OUTPUT_TOKENS` | `3072` |

The prompt is not a variable. It asks for the `[T:<centiseconds>]` tags that
`webvtt.py` parses, so changing it means changing the parser and its tests.
A missing or malformed setting fails the job with a message that names the
variable, never its value.

To check the captioning pipeline inside a running container with a fixed Lumen
response, run `docker compose exec -T backend python - < backend/tests/smoke/container_smoke.py`.


### Caption queue

Docker Compose starts Redis and one RQ caption worker. Once a job has local
media and is in `QUEUED_CAPTIONING`, enqueue its job ID:

```sh
docker compose exec -T backend python manage.py enqueue_caption <job_id>
```

Each worker runs one lecture at a time. To run two locally:

```sh
docker compose up -d --scale caption-worker=2
```

PostgreSQL tracks the job state. Redis holds delivery and retry data. Workers
share the local job volume and use an OS lock on each job directory. If a
process dies, the OS releases the lock so a retry can resume. The caption queue
allows one automatic retry. Compose restarts a worker that exits, and the
restarted worker's RQ maintenance recovers work a terminated worker left behind.

## GitHub Actions

CI runs on pull requests and pushes to `main`.

| Check | What it verifies |
| --- | --- |
| Lint | Ruff, GitHub Actions syntax, secrets in git history, and the resolved Compose configuration |
| Django + PostgreSQL | Schema migration drift, jobs API tests, and the website and API health checks |
| RQ + Redis smoke | Caption generation, concurrent duplicate delivery, crash recovery, retry exhaustion, and draining a 25-job backlog |
| Frontend | ESLint, Prettier, TypeScript, website unit tests, and browser tests against the Compose stack |
| smoke | All four checks passed |

A repository ruleset protects `main`:

- Every change lands through a pull request, and the `smoke` check must pass.
  Requiring one check keeps the rule stable when CI jobs are added or renamed.
- Pull requests merge by squash only. Force pushes and deleting `main` are blocked.
- GitHub Actions must be pinned to a full commit SHA.
- CI scans the full git history for secrets with gitleaks.

Install Ruff 0.11.13 and run `ruff format backend` and `ruff check backend`
before pushing. CI fails if either would change or flag a file. To run both
automatically on every commit, install [pre-commit](https://pre-commit.com) and
run `pre-commit install` once in your clone. The rules in
`ruff.toml` check Python errors, unused names, import order, common bug
patterns, timezone-aware datetime usage, unused lint suppressions, simpler
control flow, `pathlib` over `os` file calls, and syntax that can be modernized
for Python 3.12. If Go is installed,
`go run github.com/rhysd/actionlint/cmd/actionlint@v1.7.7` checks the workflows
locally.

Run the container checks from the repo root:

```sh
docker compose -p scribear-check up --build --detach --wait backend redis
docker compose -p scribear-check exec -T backend python manage.py makemigrations --check --dry-run
docker compose -p scribear-check exec -T backend sh -c 'python -m venv --system-site-packages /tmp/test-venv && /tmp/test-venv/bin/pip install -q --no-cache-dir --no-deps -r /dev/stdin' < backend/requirements-dev.txt
docker compose -p scribear-check exec -T backend /tmp/test-venv/bin/pytest --ds=scribear.settings -p no:cacheprovider api
docker compose -p scribear-check exec -T backend python - < backend/tests/smoke/container_smoke.py
docker compose -p scribear-check run --build --rm --no-deps -T caption-worker python - < backend/tests/smoke/caption_worker_smoke.py
docker compose -p scribear-check down --volumes
```

These commands use a separate Compose project with disposable volumes. Keep
its regular caption worker stopped while running the smoke test, since the
test starts its own workers. The test uses fixed transcription responses.
pytest-django creates and removes a separate database for the API suite. The
test tools are pinned in `backend/requirements-dev.txt` and installed next to
the image's packages, so the deployed image stays free of them.

The Actions run summary includes branch coverage reports for the Django API
suite, the captioning unit tests, the RQ worker code that the Redis smoke
test exercises, and the website's unit tests. The website report counts every
file under `web/src`, including files no test imports. Read the `Missing` column for missed lines
and branch destinations, such as `84->87`. Coverage.py's `TOTAL` column mixes
lines and branches, so CI gates on branch coverage alone: covered branches
out of all branches, checked by `.github/scripts/check_branch_coverage.py`.
The run summary lists each suite's branch percentage. CI fails if any drops
below its minimum in `.github/workflows/ci.yml`. Raise the minimum when a change
improves coverage. The worker report covers forked work horses through
`backend/tests/smoke/worker.coveragerc`. The crash recovery and Redis restart probes
kill or restart processes, so they run without coverage.

### Deferred coverage policy

- Retain the detailed HTML coverage reports as downloadable artifacts.

Tests live in five places:

- `backend/api/tests/`: Django jobs API tests, one `test_<module>.py` per
  module under test, written as pytest functions. pytest-django runs them
  against PostgreSQL. Shared fixtures are in `conftest.py`, request helpers in
  `helpers.py`.
- `backend/tests/`: captioning unit tests that run without Django or Docker:
  `PYTHONPATH=backend pytest -p no:django backend/tests` after installing
  `backend/requirements.txt` and `backend/requirements-dev.txt`. Lumen calls
  are answered by fixed responses through httpx's `MockTransport`.
- `backend/tests/smoke/`: Docker scripts that exercise real workers, Redis,
  and FFmpeg. CI runs each one explicitly, so add a step to
  `.github/workflows/ci.yml` for a new smoke script.
- `web/src/`: website unit tests beside the code they cover, named
  `<module>.test.ts` or `.test.tsx`. They run in jsdom with a fake `fetch`.
- `web/e2e/`: Playwright tests that drive Chromium against the running
  Compose stack. `web/e2e/backend.ts` moves jobs to the processing, completed,
  and failed states inside the backend container.

Run the website checks from `web/`:

```sh
npm ci
npm run lint
npm run format:check
npm run typecheck
npm run coverage
docker compose up --build --detach --wait web
npx playwright install chromium
npm run e2e
```

`npm run e2e` creates jobs in the stack it tests. Set `E2E_BASE_URL` or
`E2E_COMPOSE_PROJECT` to point it at a stack on another port or project name.

## Updating build dependencies

The backend image installs the exact Linux runtime versions in
`backend/requirements.txt`. `backend/.python-version` records the Python version
they are compiled for; keep it in step with the Dockerfile's base image. To
refresh the pins from the direct dependencies in `backend/requirements.in`, run
the following from the repository root with uv installed:

```sh
uv pip compile backend/requirements.in --python-version "$(cat backend/.python-version)" --python-platform linux --no-header --no-annotate --no-strip-extras --upgrade -o backend/requirements.txt
uv pip compile backend/requirements-dev.in --python-version "$(cat backend/.python-version)" --python-platform linux --no-header --no-annotate --no-strip-extras --upgrade -o backend/requirements-dev.txt
```

`requirements-dev.in` lists the test tools (pytest, pytest-django, coverage)
and is constrained by `requirements.txt`, so compile the runtime pins first.
Leave out `--upgrade` to resolve again while keeping the current pins. CI runs
that resolution and fails if either file is missing pins or has extra ones.

Dependabot regenerates the pins with pip-compile and reads
`backend/.python-version` to choose the Python version. Without that file it
used its newest Python, where some dependencies such as `typing-extensions`
don't apply, and dropped them.

For Docker image updates, use the official tag's multi-platform index digest so
both Apple Silicon and Linux AMD64 can build it. For checkout updates, verify the
release commit in `actions/checkout`. Review the pin changes together with the
Compose smoke test results before merging.

## Deferred media cleanup

- Decide how long to keep source audio, intermediate files, and WebVTT
  downloads after a job reaches a terminal state.
- Decide whether cleanup runs as a scheduled job or a separate service.
  Preserve files still needed by active jobs and retries, and define what the
  download API returns after captions expire.
- Keep file retention independent of Redis task expiry and decide whether
  PostgreSQL job history remains visible after its files are removed.
- Include the per-job Lumen chunk cache (`<job_id>.lumen-cache-v1/`), which
  stays after the VTT is written. Decide cleanup after the frontend and the
  VTT download responses are finished.

## First product milestone

Add YouTube URL submission, a durable job record, a tracking link, status
polling, and recent jobs for the current browser session. A test worker will
complete submitted jobs while we verify the flow and retry-safe submission keys.

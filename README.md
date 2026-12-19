# ScribeAR Caption Service

ScribeAR turns a public YouTube video link into downloadable WebVTT captions.

## How it works

1. **Submit.** The home page's form posts the link to Django. `api/validators.py`
   asks yt-dlp whether it names a YouTube video and stores the canonical
   `https://www.youtube.com/watch?v=<id>` link.
2. **Queue.** `api/tasks.py` `submit()` reuses the video's job if one is
   queued, processing, or completed. Otherwise it creates a job and defers a
   Procrastinate task in the same database transaction. The browser goes to
   the job's page, `/jobs/<job_id>:<signature>/`, which refreshes every 5
   seconds until the job finishes. That signed page is the shareable link:
   the job ID alone, as it appears in logs and the queue, opens nothing.
3. **Download.** A worker (`manage.py procrastinate worker`) downloads the
   audio with yt-dlp into `/data/jobs/<job_id>/media.<ext>`
   (`captioning/youtube.py`). Live streams and videos over 4 hours are
   refused with a message.
4. **Caption.** `captioning.caption_file()` decodes the audio with FFmpeg,
   splits it at pauses into chunks of about 2 minutes, sends each to Lumen's
   Granite Speech model, and writes `/data/jobs/<job_id>/<job_id>.vtt`.
5. **Finish.** The job is marked completed, and its page offers the file at
   `/jobs/<job_id>:<signature>/captions.vtt`. A failed job shows one sentence explaining
   why, and the video can be submitted again.

The home page also lists the jobs this browser submitted, kept in its signed
session cookie for 14 days after the last visit.

### Retries and crashes

- A failed download or Lumen request is retried twice, a minute apart. The
  downloaded file and every finished Lumen chunk stay on disk, so a retry
  repeats no finished work. After the last attempt the job fails.
- If a worker dies mid-job (a killed container, a reboot), Procrastinate
  notices its missing heartbeat. Every 5 minutes `retry_stalled_jobs` requeues
  its job, and that also counts as an attempt.
- Compose restarts a worker that exits. Each worker captions one video at a
  time; run more with `docker compose up -d --scale caption-worker=2`.
- When more than 20 jobs are unfinished (`SCRIBEAR_MAX_UNFINISHED_JOBS`), new
  videos are turned away with a message. Videos already in the queue are not.

## Local development

From a fresh checkout, install Docker with Compose v2 and run the following
from the repository root:

```sh
cp -n .env.example .env
docker compose up --build --detach --wait
curl --fail http://127.0.0.1:8080/health/
```

Open http://127.0.0.1:8080. Set `SCRIBEAR_PORT` to use another port. To caption
for real, set `LUMEN_API_KEY` in `.env` before starting the stack. Everything
else, including the tests, runs without it.

The stack has four services:

| Service | Role |
| --- | --- |
| `web` | Nginx: serves `backend/api/static/`, adds the Content Security Policy, proxies the rest to `backend` |
| `backend` | Django under gunicorn; applies migrations on start |
| `caption-worker` | `manage.py procrastinate worker`: downloads and captions |
| `db` | PostgreSQL 17: jobs and the Procrastinate queue |

Stop the stack with `docker compose down`. The named volumes keep the database
and job files.

Compose refuses to start until `DJANGO_SECRET_KEY` and `POSTGRES_PASSWORD` are
set. The values in `.env.example` are public and only for local development
and CI. Before deploying, set unique secrets in that machine's `.env`, for
example with `python3 -c "import secrets; print(secrets.token_urlsafe(50))"`.
Changing `DJANGO_SECRET_KEY` resets every browser's recent-jobs list and
breaks every job link already shared.
Changing `POSTGRES_PASSWORD` after the database volume exists requires
updating the password inside PostgreSQL too.

Before an HTTPS deployment, the proxy needs to send `X-Forwarded-Proto`, and
Django needs `SECURE_PROXY_SSL_HEADER` and `CSRF_TRUSTED_ORIGINS`. Without
them Django refuses every submission as a CSRF failure.

### Settings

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
| `SCRIBEAR_SESSION_COOKIE_NAME` | `scribear_session` |
| `SCRIBEAR_SESSION_COOKIE_MAX_AGE` | `1209600` (14 days), positive seconds |
| `SCRIBEAR_SESSION_COOKIE_SECURE` | `false`; also accepts `1/0`, `yes/no`, `on/off` |
| `SCRIBEAR_MAX_UNFINISHED_JOBS` | `20`, positive; across all users |
| `SCRIBEAR_RECENT_JOBS_LIMIT` | `20`, from 1 to 50; the session cookie holds the list |
| `SCRIBEAR_LOG_LEVEL` | `INFO`; one of `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |

Lumen settings live in `backend/captioning/config.py`. Each can be overridden
by an environment variable:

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

### Working with jobs

Procrastinate's command line runs inside the backend container:

```sh
docker compose exec backend python manage.py procrastinate healthchecks
docker compose exec backend python manage.py procrastinate shell   # list, retry, cancel jobs
```

Workers delete a Procrastinate job once it succeeds; failed ones stay in the
`procrastinate_jobs` table with their attempts for inspection. Each failure's
traceback is in the worker's log (`docker compose logs caption-worker`).

## Checks

CI runs on pull requests and pushes to `main`:

| Check | What it verifies |
| --- | --- |
| Lint | pre-commit (Ruff, file checks, gitleaks), requirement pins, workflow syntax, git-history secrets, Compose configuration |
| Django + PostgreSQL | System check, migration drift, the jobs and page tests with branch coverage, and the site through Nginx |
| Captioning, types and worker | mypy, captioning unit tests with branch coverage, FFmpeg and Deno in the image, and a real worker captioning a job and recovering one whose worker was killed |
| smoke | All three passed |

A repository ruleset protects `main`: changes land by squash-merged pull
request after `smoke` passes, Actions are pinned to full commit SHAs, and force
pushes are blocked.

Run them locally from the repo root:

```sh
pre-commit run --all-files
DJANGO_SECRET_KEY=x DJANGO_ALLOWED_HOSTS=x POSTGRES_HOST=x POSTGRES_DB=x POSTGRES_USER=x POSTGRES_PASSWORD=x mypy
PYTHONPATH=backend pytest -p no:django backend/tests
docker compose -p scribear-check up --build --detach --wait backend
docker compose -p scribear-check exec -T backend python manage.py makemigrations --check --dry-run
docker compose -p scribear-check exec -T backend sh -c 'python -m venv --system-site-packages /tmp/test-venv && /tmp/test-venv/bin/pip install -q --no-cache-dir --no-deps -r /dev/stdin' < backend/requirements-dev.txt
docker compose -p scribear-check exec -T backend /tmp/test-venv/bin/pytest --ds=scribear.settings -p no:cacheprovider api
docker compose -p scribear-check exec -T backend python - < backend/tests/smoke/container_smoke.py
docker compose -p scribear-check run --build --rm --no-deps -T -v "$PWD/backend/tests/smoke:/smoke-tests:ro" -e PYTHONPATH=/app caption-worker python /smoke-tests/worker_smoke.py
docker compose -p scribear-check down --volumes
```

The worker smoke test stubs YouTube and Lumen, so it needs neither network
access nor a key. It waits about 35 seconds for Procrastinate to notice the
killed worker.

Tests live in three places:

- `backend/api/tests/`: Django tests for the pages, tasks, validators,
  settings and migrations, one `test_<module>.py` per module, run by
  pytest-django against PostgreSQL.
- `backend/tests/`: captioning and download tests that run without Django or
  Docker. Lumen answers through httpx2's `MockTransport`; yt-dlp is replaced
  by a fake `YoutubeDL`.
- `backend/tests/smoke/`: Docker scripts for the real image and worker. CI
  runs each one explicitly.

The run summary lists branch coverage (covered branches out of all branches)
for the Django suite and the captioning tests. CI fails if either drops below
its minimum in `.github/workflows/ci.yml`, checked by
`.github/scripts/check_branch_coverage.py`.

## Updating dependencies

The backend image installs the exact versions in `backend/requirements.txt`,
compiled for the Python version in `backend/.python-version`. To refresh the
pins, run from the repository root with uv installed:

```sh
uv pip compile backend/requirements.in --python-version "$(cat backend/.python-version)" --python-platform linux --no-header --no-annotate --no-strip-extras --upgrade -o backend/requirements.txt
uv pip compile backend/requirements-dev.in --python-version "$(cat backend/.python-version)" --python-platform linux --no-header --no-annotate --no-strip-extras --upgrade -o backend/requirements-dev.txt
```

Leave out `--upgrade` to resolve again while keeping the current pins. CI
fails if either file is missing pins or has extra ones. Dependabot opens the
monthly update pull requests; keep yt-dlp current, since YouTube changes break
old releases.

Pico CSS (`backend/api/static/api/pico.classless.min.css`, MIT) is a copy of
the `@picocss/pico` package's file. To update it, copy the same file from a
newer release.

## Not done yet

- **Media cleanup.** Downloads, cached Lumen chunks and VTT files stay in
  `/data/jobs/` forever. Decide how long to keep them, delete them in a
  Procrastinate periodic task, and show an "expired" state on the job page.
- **Video titles.** Pages show the link. yt-dlp already fetches the title
  while downloading; storing it needs a column.

# ScribeAR Caption Service

[![CI](https://github.com/rahilmittal44/scribear-caption-service/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rahilmittal44/scribear-caption-service/actions/workflows/ci.yml)

Paste a public YouTube link and get back a timed WebVTT caption file, no account
required. Audio is transcribed using speech-to-text models hosted on
[Lumen](https://lumen.ncsa.illinois.edu) at NCSA.

This is a proof of concept built by a student team for CS 497 at the University
of Illinois. It runs end to end locally, though it isn't deployed anywhere yet.

| Submit a link | Download the captions |
| --- | --- |
| ![Home page with a box for a YouTube link](docs/images/home.png) | ![Job page with a button to download the captions](docs/images/ready.png) |

[Getting started](#getting-started) ·
[How it works](#how-it-works) ·
[How captioning works](#how-captioning-works) ·
[GitHub Actions](#github-actions) ·
[Known limitations](#known-limitations) ·
[Future work](#future-work) ·
[Contributing](#contributing) ·
[Reference](#reference)

## Getting started

You'll need Git, [Docker](https://docs.docker.com/get-docker/) (with Compose v2),
and a Lumen API key. You can still run the app without a key, though captioning
itself won't work.

1. Clone the repo and create a local `.env` file:

   ```sh
   git clone https://github.com/rahilmittal44/scribear-caption-service.git
   cd scribear-caption-service
   cp -n .env.example .env
   ```

2. Add your Lumen API key to `.env` as `LUMEN_API_KEY`.
3. Start the stack:

   ```sh
   docker compose up --build --detach --wait
   ```

4. Open <http://127.0.0.1:8080> and try a short YouTube video.

When you're done, run `docker compose down`. Your jobs and caption files are kept
unless you also pass `--volumes`.

**Quick troubleshooting**

- If port 8080 is already taken, set `SCRIBEAR_PORT` in `.env`.
- If you see "Set DJANGO_SECRET_KEY in .env", make sure you copied
  `.env.example` to `.env`.
- If you get "Could not download this video", try opening the link in your
  browser. It may be private, or your network might be blocking YouTube.
- For anything else, check the worker logs with
  `docker compose logs caption-worker`.

## How it works

Captioning a full lecture takes several minutes, which is way too long for an
HTTP request. Instead, the Django app just saves the job and puts a task in
PostgreSQL, and a background worker picks it up from there.

```mermaid
flowchart TB
    user(["Browser"])
    site["<b>Website</b><br/>Nginx + Django"]

    subgraph pg["<b>PostgreSQL</b>"]
        jobs[("<b>Jobs</b>")]
        queue[("<b>Task queue</b>")]
    end

    worker["<b>Worker</b><br/>Procrastinate"]
    youtube["YouTube"]
    speech["Speech to text"]

    user <-->|"link in, captions out"| site
    site <-->|"save job, read status"| jobs
    site -->|"add task"| queue
    jobs <-->|"update status"| worker
    queue -->|"take next task"| worker
    worker <-->|"link in, audio out"| youtube
    worker <-->|"audio in, captions out"| speech

    classDef outside stroke-dasharray: 5 5
    class user,youtube,speech outside
    classDef truth fill:#336791,stroke:#1f425f,color:#ffffff
    class jobs,queue truth
```

PostgreSQL is the source of truth: it holds every job's status and the queue of
waiting work. The website and worker never talk directly, so either one can
restart without dropping a job. They only share a disk volume for the downloaded
audio and generated `.vtt` files.

Docker Compose runs four services: `web` (Nginx), `backend` (Django), `db`
(PostgreSQL), and `caption-worker`. Dashed boxes in the diagram are outside it.

We kept the stack intentionally small:

- Using PostgreSQL for the task queue avoids running Redis and lets us save a job
  and enqueue its task in the same transaction.
- The frontend is just two server-rendered Django pages (styled with Pico CSS),
  so there's no JS build step and we can keep scripts blocked.
- Rather than building user accounts, each job gets a signed link. Anyone with
  the link can open it, but guessing a job ID won't work.

### From link to captions

```mermaid
%%{init: {"sequence": {"mirrorActors": false, "width": 100, "actorMargin": 15, "diagramMarginY": 40}}}%%
sequenceDiagram
    autonumber
    actor U as Browser
    participant D as Django
    participant P as PostgreSQL
    participant W as Worker

    U->>D: Submit a link
    D->>P: Save job + task
    D-->>U: Open the job's page
    P->>W: Next task

    create participant Y as YouTube
    W->>Y: Request the audio
    destroy Y
    Y-->>W: Audio file
    Note over W: Save the file to disk
    Note over W: Cut it at pauses into<br/>chunks of up to 2 min

    loop One chunk at a time
        create participant L as Lumen
        W->>L: Send the chunk's audio
        L-->>W: Words + end times
    end
    Note over W: Join all the words into<br/>one caption file
    W->>P: Mark job completed

    loop Meanwhile, every 5 s
        U->>D: Is it done?
        D->>P: Read job status
    end
    U->>D: Download captions
```

### Job lifecycle

```mermaid
flowchart TB
    queued(["queued"]) --> processing(["processing"])
    processing -->|"captions written"| completed(["completed"])
    processing -->|"rejected, or out of retries"| failed(["failed"])
```

Failed downloads or Lumen calls are retried twice, a minute apart, resuming from
whatever is already on disk. If a worker crashes mid-job, a check that runs every
5 minutes puts the job back in the queue. Submitting the same video again opens
its existing captions, unless the previous attempt failed, in which case it
starts a new job.

### Project layout

| Path | What's in it |
| --- | --- |
| [`backend/api/`](backend/api) | Django app: pages, forms, jobs, and background tasks |
| [`backend/captioning/`](backend/captioning) | Downloading and captioning logic, kept separate from Django (enforced in CI) |
| [`backend/scribear/`](backend/scribear) | Django settings and environment parsing |
| [`deploy/nginx.conf`](deploy/nginx.conf) | Reverse proxy, static files, and security headers |
| [`compose.yaml`](compose.yaml) | Docker Compose setup for all four services |

## How captioning works

On the worker side, yt-dlp downloads the audio and FFmpeg finds the pauses. The
worker splits the audio there into chunks of up to 2 minutes, since a whole
lecture is too big for a single request, and sends each one to the speech-to-text
models hosted on Lumen. If a chunk is still too big, the worker halves it and
tries again.

```mermaid
flowchart TB
    audio["Downloaded audio"] --> split["Split at pauses<br/>(FFmpeg)"]
    split --> ask["Speech-to-text<br/>models on Lumen"]
    ask -->|"too big: halve it"| split
    ask -->|"timed words"| vtt["Rebuild the timeline,<br/>write WebVTT"]
```

One quirk of the speech-to-text model is that its word timestamps wrap back to
zero every 10 seconds. [`webvtt.py`](backend/captioning/webvtt.py) tracks those
rollovers and adds 10 seconds each time the timestamp drops:

| Word | so | today | we | begin |
| --- | --- | --- | --- | --- |
| Lumen output | `[T:940]` | `[T:985]` | `[T:20]` | `[T:71]` |
| Actual end time | 9.40 s | 9.85 s | 10.20 s | 10.71 s |

## GitHub Actions

[`ci.yml`](.github/workflows/ci.yml) runs three parallel jobs on every PR and push
to `main`. All three feed into a `smoke` check that has to pass before anything is
squash-merged.

```mermaid
flowchart TB
    commit["Your commit"] --> pr["Pull request"]
    bot["Dependabot"] --> pr
    pr --> lint["<b>Lint</b>"]
    pr --> django["<b>Django +<br/>PostgreSQL</b>"]
    pr --> caption["<b>Captioning,<br/>types and worker</b>"]
    lint --> smoke["<b>smoke</b><br/>all three passed"]
    django --> smoke
    caption --> smoke
    smoke -->|"squash merge"| main(["main"])
```

| Job | What it checks |
| --- | --- |
| Lint | Code style, secrets anywhere in the Git history, pinned versions, and Compose and workflow files |
| Django + PostgreSQL | Page, job, and migration tests, plus a check through Nginx |
| Captioning, types and worker | Strict mypy, unit tests for the captioning package, and a smoke test that kills a real worker mid-job to verify recovery |

Tests mock out YouTube and Lumen, so CI needs no API key or quota, while still
running against the real Docker image, PostgreSQL, and worker. Branch coverage
floors are 95% for Django and 80% for captioning. Dependabot opens monthly update
PRs that go through the same checks.

## Known limitations

- This is only configured for `localhost` right now. Deploying behind HTTPS
  requires sending `X-Forwarded-Proto` from the proxy and configuring
  `SECURE_PROXY_SSL_HEADER` and `CSRF_TRUSTED_ORIGINS` in Django, otherwise form
  submissions will fail CSRF checks.
- Captions aren't perfect. In our test video, "trunks" came out as "prongs", and
  the text is mostly lowercase without punctuation, so plan to review them before
  relying on them.
- Only public, finished videos up to 4 hours long are supported (no live streams,
  playlists, or private videos).
- Downloads depend on yt-dlp keeping up with YouTube changes, and some networks
  block YouTube. Make sure you have the right to download any video you submit.
- Only one video is processed at a time by default, though you can add workers
  with `docker compose up -d --scale caption-worker=2`. Once there are 20
  unfinished jobs, new videos are turned away.
- Audio and caption files are never cleaned up automatically and stay on disk
  until you remove them.
- Job pages display the YouTube URL rather than the video title.

## Future work

- Transcribe audio chunks in parallel instead of one at a time, so long lectures
  finish faster and the service can scale.
- Rotate download IP addresses so YouTube rate limits don't block the whole
  service.

## Contributing

See [`AGENTS.md`](AGENTS.md) for the full set of guidelines. The short version:

- Branch off `main` and open a pull request. Direct pushes are blocked, and PRs
  need a passing `smoke` check to merge.
- Run `pre-commit install` once so style and secret checks run on every commit.
- Add tests for any behavior change (bug fixes should include a test that fails
  before the fix).
- Keep functions small, add type annotations everywhere, and avoid magic numbers.
- Never commit secrets. Keep them in `.env`, which is gitignored (see
  [`SECURITY.md`](SECURITY.md)).
- Check in before changing the database schema, queue, deployment setup, or
  dependencies, or before running tests that spend Lumen quota.

## Reference

<details>
<summary><b>Running checks locally</b></summary>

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

The worker smoke test stubs YouTube and Lumen, so it doesn't need network access
or an API key. It takes about 35 seconds while waiting for Procrastinate to detect
the killed worker.

Test files live in three places:

- `backend/api/tests/`: Django tests (pages, tasks, validators, settings,
  migrations) run with pytest-django against PostgreSQL.
- `backend/tests/`: standalone captioning and download tests using httpx2's
  `MockTransport` and a fake `YoutubeDL` (no Django or Docker needed).
- `backend/tests/smoke/`: Docker scripts that check the backend image (FFmpeg,
  Deno, and the job volume) and worker recovery.

</details>

<details>
<summary><b>Django and app settings</b></summary>

Parsed in `backend/scribear/environment.py`. Missing or invalid values stop
startup and list every bad variable (with secrets masked). Leaving an optional
variable empty falls back to its default.

| Variable | Default | Notes |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | Required | Changing it resets recent-job lists and invalidates shared job links |
| `POSTGRES_PASSWORD` | Required | If changed after the database is created, update the password inside PostgreSQL too |
| `DJANGO_ALLOWED_HOSTS` | Required | Comma-separated hostnames; set by Compose |
| `POSTGRES_HOST`, `POSTGRES_DB`, `POSTGRES_USER` | Required | Set by Compose |
| `SCRIBEAR_DATA_DIR` | `/data` | Directory for audio and caption files |
| `SCRIBEAR_SESSION_COOKIE_NAME` | `scribear_session` | Session cookie name |
| `SCRIBEAR_SESSION_COOKIE_MAX_AGE` | `1209600` | 14 days, in seconds; must be positive |
| `SCRIBEAR_SESSION_COOKIE_SECURE` | `false` | Also accepts `1/0`, `yes/no`, `on/off` |
| `SCRIBEAR_MAX_UNFINISHED_JOBS` | `20` | Cap across all users; must be positive |
| `SCRIBEAR_RECENT_JOBS_LIMIT` | `20` | From 1 to 50; the list is stored in the session cookie |
| `SCRIBEAR_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL` |

The values in `.env.example` are public and only meant for local development and
CI. Before deploying anywhere, generate real secrets, for example with
`python3 -c "import secrets; print(secrets.token_urlsafe(50))"`.

</details>

<details>
<summary><b>Lumen settings</b></summary>

Defined in `backend/captioning/config.py`, all overridable with environment
variables:

| Variable | Default | Notes |
| --- | --- | --- |
| `LUMEN_API_KEY` | Required | API key for Lumen |
| `LUMEN_BASE_URL` | `https://lumen.ncsa.illinois.edu/v1` | API base URL |
| `LUMEN_MODEL` | `granite-speech-4.1-2b-plus` | Speech-to-text model name |
| `LUMEN_TIMEOUT_SECONDS` | `240` | Per-request timeout |
| `LUMEN_MAX_RETRIES` | `2` | Retries on rate limits, server errors, and dropped connections |
| `LUMEN_MAX_OUTPUT_TOKENS` | `3072` | Max output tokens per chunk |

The transcription prompt itself isn't configurable, because it asks for the
`[T:<centiseconds>]` tags that `webvtt.py` parses. Changing it means updating the
parser and its tests.

</details>

<details>
<summary><b>Inspecting and retrying jobs</b></summary>

You can run Procrastinate's CLI inside the backend container:

```sh
docker compose exec backend python manage.py procrastinate healthchecks
docker compose exec backend python manage.py procrastinate shell   # list, retry, cancel jobs
```

Completed tasks are removed automatically, while failed ones stay in the
`procrastinate_jobs` table along with their attempts. Full tracebacks are in
`docker compose logs caption-worker`.

</details>

<details>
<summary><b>Updating dependencies</b></summary>

Packages are pinned in `backend/requirements.txt` for the Python version in
`backend/.python-version`. Docker images and GitHub Actions are pinned by hash. To
refresh the Python pins with uv:

```sh
uv pip compile backend/requirements.in --python-version "$(cat backend/.python-version)" --python-platform linux --no-header --no-annotate --no-strip-extras --upgrade -o backend/requirements.txt
uv pip compile backend/requirements-dev.in --python-version "$(cat backend/.python-version)" --python-platform linux --no-header --no-annotate --no-strip-extras --upgrade -o backend/requirements-dev.txt
```

Drop `--upgrade` to re-resolve while keeping current pins. CI fails if either file
is missing pins or has extra ones. Keep yt-dlp reasonably up to date, since
YouTube changes tend to break older versions.

Pico CSS (`backend/api/static/api/pico.classless.min.css`, MIT) is copied directly
from the `@picocss/pico` package. To update it, copy the same file from a newer
release.

</details>

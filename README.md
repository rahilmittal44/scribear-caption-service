# ScribeAR Caption Service

[![CI](https://github.com/rahilmittal44/scribear-caption-service/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rahilmittal44/scribear-caption-service/actions/workflows/ci.yml)

Paste a public YouTube link and get back a timed caption file (WebVTT). No
account needed. Speech is transcribed by the Granite Speech model on
[Lumen](https://lumen.ncsa.illinois.edu), hosted at NCSA.

> **Status:** proof of concept, built by a student team for CS 497 at the
> University of Illinois. It works end to end on a laptop and is not deployed.

| Submit a link | Download the captions |
| --- | --- |
| ![Home page with a box for a YouTube link](docs/images/home.png) | ![Job page with a button to download the captions](docs/images/ready.png) |

[Setup](#setup) ·
[Architecture](#architecture) ·
[How captioning works](#how-captioning-works) ·
[GitHub Actions](#github-actions) ·
[Caveats](#caveats) ·
[Contributing](#contributing) ·
[Reference](#reference)

## Setup

You need Git, [Docker](https://docs.docker.com/get-docker/) with Compose v2, and
a Lumen API key. Without a key everything runs except captioning itself.

1. Get the code and create your settings file:

   ```sh
   git clone https://github.com/rahilmittal44/scribear-caption-service.git
   cd scribear-caption-service
   cp -n .env.example .env
   ```

2. Put your key in `.env` as `LUMEN_API_KEY`.
3. Start it:

   ```sh
   docker compose up --build --detach --wait
   ```

4. Open <http://127.0.0.1:8080> and paste a short YouTube link.

Stop it with `docker compose down`. Jobs and captions are kept; add `--volumes`
to delete them too.

| Problem | Fix |
| --- | --- |
| Port 8080 is in use | Set `SCRIBEAR_PORT` in `.env` |
| "Set DJANGO_SECRET_KEY in .env" | Create `.env` (step 1) |
| "Could not download this video" | Open the video in your browser. If that fails too, it is private or your network blocks YouTube |
| Anything else | Read the worker's log: `docker compose logs caption-worker` |

## Architecture

Captioning a lecture takes minutes, too long for a web request. So the website
only records the job, and a separate worker does the slow part.

```mermaid
flowchart LR
    user(["Browser"])

    subgraph compose["Docker Compose"]
        web["<b>web</b><br/>Nginx"]
        backend["<b>backend</b><br/>Django"]
        db[("<b>db</b><br/>PostgreSQL:<br/>jobs + task queue")]
        worker["<b>caption-worker</b><br/>Procrastinate"]
        files[("Job files:<br/>audio + captions")]
    end

    youtube["YouTube"]
    lumen["Lumen<br/>speech-to-text"]

    user <--> web <--> backend
    backend -->|"save job + task"| db
    db <-->|"next task, status"| worker
    worker -->|"write"| files
    files -->|"download"| backend
    youtube -->|"audio"| worker
    worker <-->|"audio / timed words"| lumen
```

**From link to captions**

```mermaid
sequenceDiagram
    actor U as Browser
    participant D as Django
    participant P as PostgreSQL
    participant W as Worker
    participant Y as YouTube
    participant L as Lumen

    U->>D: Submit a link
    D->>P: Save the job and queue its task
    D-->>U: Open the job's page
    P->>W: Next task
    W->>Y: Download the audio
    loop Each chunk, up to 2 minutes
        W->>L: Audio
        L-->>W: Words with end times
    end
    W->>P: Captions written, job completed
    loop Every 5 seconds until finished
        U->>D: Page refreshes itself
    end
    U->>D: Download the captions
```

**Job states**

```mermaid
stateDiagram-v2
    direction LR
    [*] --> queued
    queued --> processing
    processing --> processing: retry
    processing --> completed
    processing --> failed
    completed --> [*]
    failed --> [*]
```

- **Retries:** a failed download or Lumen request is retried twice, a minute
  apart. Finished work stays on disk, so a retry continues where it stopped.
- **Crashes:** if a worker dies mid-job, its job is put back in the queue. A
  check for this runs every 5 minutes.
- **Repeats:** each video has one job. Submitting it again opens the same
  captions; after a failure it can be submitted again.

**Why it is built this way**

| Choice | Reason |
| --- | --- |
| Task queue in PostgreSQL, not Redis | One less service, and a job and its task are saved together or not at all |
| Django templates, not a JavaScript app | The site is two pages; it needs no build step and can block all scripts |
| Signed job links, not accounts | Anyone with the link can open a job, but a job ID alone opens nothing |

**Where the code lives**

| Path | Contents |
| --- | --- |
| [`backend/api/`](backend/api) | The website: jobs, form, pages and background tasks |
| [`backend/captioning/`](backend/captioning) | Download and captioning, independent of Django (CI enforces this) |
| [`backend/scribear/`](backend/scribear) | Django settings |
| [`deploy/nginx.conf`](deploy/nginx.conf) | Proxy, static files and security policy |
| [`compose.yaml`](compose.yaml) | The four services |

## How captioning works

```mermaid
flowchart LR
    audio["Audio"] --> split["FFmpeg finds pauses,<br/>audio is split there"]
    split --> cached{"Chunk<br/>saved?"}
    cached -->|"no"| ask["Send to<br/>Lumen"]
    ask -->|"too big: halve it"| cached
    ask -->|"save"| words["Timed<br/>words"]
    cached -->|"yes"| words
    words --> vtt["Rebuild the timeline,<br/>write WebVTT"]
```

Two limits of the model shaped this:

- **A full lecture is too large for one request,** so audio is split into chunks
  of up to 2 minutes, at a pause when there is one.
- **Word times restart every 10 seconds,** so [`webvtt.py`](backend/captioning/webvtt.py)
  adds 10 seconds each time they go down:

  | Word | so | today | we | begin |
  | --- | --- | --- | --- | --- |
  | Lumen returns | `[T:940]` | `[T:985]` | `[T:20]` | `[T:71]` |
  | Real end time | 9.40 s | 9.85 s | 10.20 s | 10.71 s |

## GitHub Actions

[`ci.yml`](.github/workflows/ci.yml) runs on every pull request and every push to
`main`.

```mermaid
flowchart LR
    commit["Your commit"] --> pr["Pull request"]
    bot["Dependabot,<br/>monthly"] --> pr

    subgraph ci["CI, in parallel"]
        lint["<b>Lint</b>"]
        django["<b>Django + PostgreSQL</b>"]
        caption["<b>Captioning, types<br/>and worker</b>"]
    end

    pr --> lint & django & caption
    lint & django & caption --> smoke{"<b>smoke</b><br/>all passed?"}
    smoke -->|"squash merge"| main(["main"])
```

| Check | What it verifies |
| --- | --- |
| Lint | Code style, leaked secrets (whole Git history), pinned versions, workflow and Compose files |
| Django + PostgreSQL | Page and job tests, migrations, and the site through Nginx |
| Captioning, types and worker | Strict mypy, captioning tests, and a real worker that is killed mid-job and must recover |
| smoke | All three passed. `main` cannot be merged into without it |

- **No test calls YouTube or Lumen.** Their answers are faked, so CI needs no key
  and uses no quota. The Docker image, database and worker are real.
- **Coverage has a floor:** 95% of branches for Django and 80% for captioning.
- **Versions are pinned:** packages exactly, Docker images and Actions by hash.

## Caveats

- **Not ready for the public internet.** It only accepts `localhost`, and HTTPS
  needs [extra settings](#reference).
- **Captions contain mistakes.** In our test video, "trunks" came out as
  "prongs". Text is mostly lowercase with no punctuation. Review captions before
  relying on them.
- **Public, finished videos only,** up to 4 hours. No live streams, playlists or
  private videos.
- **YouTube can break it.** Downloads depend on yt-dlp keeping up with YouTube's
  changes, and some networks block YouTube. Only caption videos you have the
  right to download.
- **One video at a time.** Add workers with
  `docker compose up -d --scale caption-worker=2`. Past 20 unfinished jobs, new
  videos are turned away.
- **Files are never deleted.** Audio and captions stay on disk until you remove
  them.
- **No video titles.** Pages show the link instead.

## Contributing

[`AGENTS.md`](AGENTS.md) has the full rules, for people and coding agents alike.
The main ones:

1. Branch from `main` and open a pull request. Direct pushes are blocked, and
   merging needs a green `smoke` check.
2. Run `pre-commit install` once. It checks style and secrets on every commit.
3. Test every behavior change. A bug fix needs a test that fails without it.
4. Type everything, keep functions small, and name every number.
5. Never commit secrets. They belong in `.env`, which Git ignores. See
   [`SECURITY.md`](SECURITY.md).
6. Ask before changing the database schema, queue, deployment or dependencies,
   and before test runs that use Lumen quota.

## Reference

<details>
<summary><b>Run the checks locally</b></summary>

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

</details>

<details>
<summary><b>Settings</b></summary>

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

</details>

<details>
<summary><b>Secrets and HTTPS</b></summary>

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

</details>

<details>
<summary><b>Inspect and retry jobs</b></summary>

Procrastinate's command line runs inside the backend container:

```sh
docker compose exec backend python manage.py procrastinate healthchecks
docker compose exec backend python manage.py procrastinate shell   # list, retry, cancel jobs
```

Workers delete a Procrastinate job once it succeeds; failed ones stay in the
`procrastinate_jobs` table with their attempts for inspection. Each failure's
traceback is in the worker's log (`docker compose logs caption-worker`).

</details>

<details>
<summary><b>Update dependencies</b></summary>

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

</details>

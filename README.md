# ScribeAR Caption Service

[![CI](https://github.com/rahilmittal44/scribear-caption-service/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/rahilmittal44/scribear-caption-service/actions/workflows/ci.yml)

Paste a public YouTube link and get back a timed caption file (WebVTT). No
account needed. Speech is transcribed by speech-to-text models hosted on
[Lumen](https://lumen.ncsa.illinois.edu) at NCSA.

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
[Future work](#future-work) ·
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

**PostgreSQL is the source of truth.** It holds every job's status and the queue
of waiting work. The website and the worker never talk to each other directly,
so either can restart without losing a job.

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

Docker Compose runs the website (`web` and `backend`), the database (`db`) and the
worker (`caption-worker`). Dashed boxes are outside it. Audio and caption files
sit on a disk volume that the website and the worker share.

**From link to captions**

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

**Job states**

```mermaid
flowchart TB
    queued(["queued"]) --> processing(["processing"])
    processing -->|"captions written"| completed(["completed"])
    processing -->|"rejected, or out of retries"| failed(["failed"])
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

The worker splits the audio into chunks, sends each one to the speech-to-text
models hosted on Lumen, and joins the results into one caption file.

```mermaid
flowchart TB
    audio["Downloaded audio"] --> split["Split at pauses<br/>(FFmpeg)"]
    split --> ask["Speech-to-text<br/>models on Lumen"]
    ask -->|"too big: halve it"| split
    ask -->|"timed words"| vtt["Rebuild the timeline,<br/>write WebVTT"]
```

Two limits of the speech-to-text model shaped this:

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
`main`. The first three checks run in parallel. Dependabot opens update pull
requests monthly, and they go through the same checks.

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

## Future work

- **Caption chunks in parallel.** Chunks go to Lumen one at a time today. Sending
  several at once would finish long lectures faster and help the service scale.
- **Rotate IP addresses for downloads.** YouTube can limit or block an address
  that downloads a lot. Spreading downloads across several would keep one block
  from stopping the service.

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

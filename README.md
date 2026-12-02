# ScribeAR Caption Service

ScribeAR will turn a public YouTube video URL into downloadable WebVTT captions.

## Local development

With Docker and Compose installed, run:

```sh
docker compose up --build --detach --wait
curl --fail http://127.0.0.1:8080/api/health/
```

Open http://127.0.0.1:8080 for the website. Nginx serves the static frontend and
proxies same-origin API calls to Django. The health endpoint checks PostgreSQL.
Set `SCRIBEAR_PORT` in your shell or an untracked `.env` file to change the port.

Stop the stack with `docker compose down`. The named volume keeps PostgreSQL data.
The Compose defaults are for local development and CI. Configure credentials,
allowed hosts, and HTTPS before deploying to the VM.

## GitHub Actions

CI runs on pull requests and pushes to `main`. It builds and starts the Compose
stack, checks the website and database-backed API, and tears down the CI stack.

## Updating build dependencies

The backend image installs the exact Linux runtime versions in
`backend/requirements.txt`. To refresh these from the direct dependencies, run
the following from the repository root with uv installed.

```sh
uv pip compile backend/requirements.in --python-version 3.12 --python-platform linux --upgrade -o backend/requirements.txt
```

For Docker image updates, use the official tag's multi-platform index digest so
both Apple Silicon and Linux AMD64 can build it. For checkout updates, verify the
release commit in `actions/checkout`. Review the pin changes together with the
Compose smoke test results before merging.

## First product milestone

Add YouTube URL submission, a durable job record, a tracking link, status
polling, and recent jobs for the current browser session. A test worker will
complete submitted jobs while we verify the flow and retry-safe submission keys.

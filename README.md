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

## First product milestone

Add YouTube URL submission, a durable job record, a tracking link, status
polling, and recent jobs for the current browser session. A test worker will
complete submitted jobs while we verify the flow and retry-safe submission keys.

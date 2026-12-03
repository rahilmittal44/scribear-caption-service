# ScribeAR contributor instructions

## Project boundaries

- ScribeAR turns public YouTube videos into downloadable WebVTT captions.
- Django jobs code owns submission and job status. Acquisition writes local
  media. The captioning package takes local media, calls Lumen, and writes VTT.
  Keep `backend/captioning/` independent of Django, PostgreSQL, Redis, RQ,
  and the project's job and settings modules. The job layer can import
  `captioning` and pass it paths or configuration. The captioning package
  can import its own modules. CI enforces this boundary through the scoped
  configuration in `backend/captioning/ruff.toml`.
- Build in small increments. Get approval before changing the schema, worker
  queue, deployment architecture, or a shared interface other work depends on.

## Job and file conventions

- Use one PostgreSQL job row per submission. The agreed statuses are
  `queued`, `processing`, `completed`, and `failed`.
- Keep job files under `/data/jobs/<job_id>/`. Store paths relative to `/data`
  in PostgreSQL. Name the caption file `<job_id>.vtt` using the ID assigned at
  submission.
- Pass local input and output paths to `captioning.caption_file()`. Once the
  VTT is written, save its path and mark the job completed in one database
  update. On failure, record a short user-facing error without credentials or
  raw provider details.
- Use a separate unguessable token for public tracking. Use the job ID for
  records, filenames, and logs.

## Editing and review

- Read the relevant code and check `git status` before editing. Preserve
  changes already in the working tree. Ask before overwriting overlapping work,
  committing, pushing, or making a major project decision.
- Keep the diff focused. Follow existing naming and structure, reuse working
  code, and add dependencies or abstractions only when the task requires them.
- **No magic numbers.** Give timeouts, thresholds, limits, conversion factors,
  and model-specific values descriptive names with explicit units where
  applicable. For example, use `MAX_CHUNK_CS` for a centisecond limit. Keep
  protocol constants tied to their source and explain non-obvious choices.
- Use comments to explain why an invariant matters or what another component
  expects. Update the relevant example or docs when a shared contract changes.
- Consider malformed input, failures partway through a job, and retries.
  Publish complete files atomically and preserve successful work when resuming.
- Keep secrets in the ignored `.env` or runtime environment. Keep
  `.env.example` aligned with the env variable names and use placeholders for
  credentials. Exclude secrets from diffs, logs, and test fixtures.

## Verification and handoff

Run the checks relevant to the change from the repo root.

```sh
PYTHONPATH=backend python3 -m unittest discover -s backend/tests
docker compose config --quiet
docker compose run --build --rm --no-deps -T backend python - < backend/tests/container_smoke.py
```

- For Django jobs API or database changes, start the Compose stack and run
  `docker compose exec -T backend python manage.py test api` against PostgreSQL.
  Run this check before handing off the change and report if it was blocked.
- Put Django jobs API tests in `backend/api/` so the Docker build includes
  them and the existing GitHub Actions step discovers them. For a new test
  suite that needs Docker, make its files and dependencies available in the
  container and add a step to `.github/workflows/ci.yml` that runs it.
- Use fixed Lumen responses in automated tests. Ask before making live calls
  that consume quota. Add regression coverage for behavior existing tests miss.
- Review the diff and run `git diff --check`. In the handoff, say what changed,
  which checks passed, and what remains unverified.

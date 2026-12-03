# Security

## Secrets

- Keep `DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD`, and `LUMEN_API_KEY` in an
  untracked `.env` file or the deployment environment. Never commit them, paste
  them into issues, or include them in logs.
- CI scans the full git history with gitleaks and fails if it finds a secret.
- If a secret is exposed, rotate it first, then remove it from the code.
  Removing it from git history does not make it safe again.

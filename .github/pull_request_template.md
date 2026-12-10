## What changed and why?

Describe the behavior a user, operator, or contributor can verify.

## How did you verify it?

List the checks you ran and what they covered. Include reproduction steps for
behavior changes and note any checks that are still pending.

## Rollout notes

If this change adds a migration, environment variable, dependency, or
operational step, describe what reviewers need to check.

## Checklist

- [ ] Job logic lives on the `Job` model or `JobQuerySet`, and request validation uses a Django form.
- [ ] New numbers have named constants with units.
- [ ] Every behavior change or bug fix has a test.
- [ ] Model changes include a generated migration.
- [ ] `pre-commit run --all-files` and `mypy` pass.
- [ ] No secrets, provider details, or file paths in responses, logs, or fixtures.

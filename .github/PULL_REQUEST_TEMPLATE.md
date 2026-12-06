## Summary

<!-- Describe what this PR changes and why. -->

## Related Issue

Closes #

## Type of Change

- [ ] Bug fix (`fix`)
- [ ] New feature (`feat`)
- [ ] Refactor / performance (`refactor` / `perf`)
- [ ] Tests (`test`)
- [ ] Documentation / chore (`docs` / `chore`)

## Database Migrations

- [ ] No schema changes
- [ ] Added Alembic migration and registered new models in `migrations/env.py` and `tests/conftest.py` (`REGISTERED_MODELS`)

## Verification Checklist

- [ ] `uv run ruff check` passes
- [ ] `uv run ruff format --check` passes
- [ ] `uv run alembic upgrade head` passes cleanly
- [ ] `uv run pytest -v` passes with tests covering the changes
- [ ] All JSON schemas use `camelCase` via `ConfigBase` / `to_camel`

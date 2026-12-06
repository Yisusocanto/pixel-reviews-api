# Contributing to Pixel Reviews API

Thank you for your interest in contributing to **Pixel Reviews API**! Whether you are fixing a bug, adding tests, improving developer experience, or proposing a new feature, your help is welcome.

Please read our [Code of Conduct](./CODE_OF_CONDUCT.md) before participating.

---

## Finding Something to Work On

- Look for issues labeled [`good first issue`](https://github.com/Yisusocanto/pixel-reviews-api/labels/good%20first%20issue) if you are new to the codebase.
- Look for [`help wanted`](https://github.com/Yisusocanto/pixel-reviews-api/labels/help%20wanted) for medium-scoped improvements and features.
- Before starting work on an open issue, leave a short comment asking to take it so two contributors do not duplicate effort.
- If you have an idea for a larger feature or schema change, open a feature request issue first to align on the design.

---

## Minimal Local Setup (Zero External API Keys Required for Tests)

You do **not** need external accounts (Twitch/IGDB, Google OAuth, Gemini, Resend, or Cloudflare R2) to run the test suite or work on core API endpoints. In `tests/conftest.py`, external dependencies (Mailer, Storage, IGDB, Gemini, and the RabbitMQ producer) are automatically stubbed.

### Prerequisites

- **Python 3.14+** and **[uv](https://docs.astral.sh/uv/getting-started/installation/)**
- **Docker** and **Docker Compose** (for PostgreSQL 17, Redis 7, and RabbitMQ 4)

### 1. Fork, clone, and install dependencies

```bash
git clone https://github.com/<your-username>/pixel-reviews-api.git
cd pixel-reviews-api
uv sync
```

### 2. Minimal `.env` for local development & tests

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

For local tests and non-external API routes, only database, cache, broker, and placeholder storage settings are needed (matching `.github/workflows/ci.yml`):

```env
ENVIRONMENT=development
DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/pixel_reviews
REDIS_URL=redis://localhost:6379/0
RABBITMQ_URL=amqp://pixel:pixel@localhost:5672
BACKEND_URL=http://localhost:8000
FRONTEND_URL=http://localhost:3000

JWT_SECRET_KEY=local_dev_jwt_secret_key
MODERATION_SERVICE_KEY=local_dev_moderation_service_key

# Required settings fields; dummy values work fine when running tests or offline routes
CF_ACCOUNT_ID=dummy_account_id
CF_BUCKET=dummy_bucket
CF_PUBLIC_URL=https://example.com
CF_ACCESS_KEY_ID=dummy_access_key
CF_SECRET_ACCESS_KEY=dummy_secret_key
```

Optional integrations (only needed if you are working on those specific services):
- `TWITCH_CLIENT_ID` & `TWITCH_CLIENT_SECRET` — live IGDB game search/metadata ingestion
- `GOOGLE_CLIENT_ID` — Google OAuth login verification
- `GEMINI_API_KEY` — Social Studio generation, TTS, and lazy Spanish translations
- `RESEND_API_KEY` — transactional emails (password reset)

### 3. Start infrastructure and run migrations

```bash
docker compose up -d db redis rabbitmq
uv run alembic upgrade head
uv run uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

Interactive OpenAPI docs are available at `http://localhost:8000/docs`.

---

## Architecture & Code Conventions

- **Domain Modules (`src/modules/<domain>/`)**: Each domain separates responsibilities across:
  - `models.py` (SQLModel tables & create/update models)
  - `schemas.py` (response/request DTOs)
  - `repository.py` (async SQLModel/SQLAlchemy queries)
  - `service.py` (business rules & transaction boundaries)
  - `dependencies.py` (FastAPI DI aliases)
  - `router.py` / `admin_router.py` (HTTP route handlers)
- **CamelCase JSON**: Request and response schemas inherit from `ConfigBase` (or SQLModel base configs with `alias_generator=to_camel`) so all JSON payloads use `camelCase`.
- **Database & Migrations**:
  - Any model or table change requires an Alembic migration:
    ```bash
    uv run alembic revision --autogenerate -m "describe your change"
    ```
  - Register every new SQLModel table in both `migrations/env.py` and `tests/conftest.py` (`REGISTERED_MODELS`).
- **Broker Safety**: Commit database writes (`await self.session.commit()`) before scheduling `BackgroundTasks` that publish to RabbitMQ so workers never consume an uncommitted record.
- **No Redundant Comments**: Keep code self-documenting; avoid unnecessary inline comments explaining *what* obvious code does.

---

## Git Workflow & Pull Requests

1. **Create a branch** from `main` using semantic prefixes:
   - `feat/<short-name>`, `fix/<short-name>`, `refactor/<short-name>`, `perf/<short-name>`, `test/<short-name>`, `docs/<short-name>`, `chore/<short-name>`
   - Never commit directly to `main`.
2. **Use [Conventional Commits](https://www.conventionalcommits.org/)** in English (e.g., `feat(reviews): add sort query parameter`, `fix(users): handle empty bio update`).
3. **Run all local checks before opening a PR** (these match GitHub Actions CI):
   ```bash
   uv run ruff check
   uv run ruff format --check
   uv run alembic upgrade head
   uv run pytest -v
   ```
4. **Open a Pull Request** against `main`:
   - Fill out the PR template and link the related issue (`Closes #<issue-number>`).
   - Keep PRs focused on a single task.
   - If you used AI coding tools, review, understand, and locally test every line before submitting.
